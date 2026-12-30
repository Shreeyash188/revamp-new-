import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from backend.AI_fix.pipeline import (
    run_fix_pipeline, scrub_secrets, build_context,
    _pace_provider_calls, _retry_after_seconds, _min_call_interval,
    ProviderBillingError,
)
from backend.AI_fix.verification import FindingRef, verify_patch
from backend.AI_fix.ratelimit import CallLimiter, RateLimitExceeded
from backend.AI_fix.guardrails import validate_patch


def test_pipeline_regressions(monkeypatch):
    results = []


    def check(name, cond, extra=""):
        results.append(("PASS" if cond else "FAIL", name, extra))


    PY_ORIG = (
        "import sqlite3\n"
        "\n"
        "def get_user(cursor, name):\n"
        '    cursor.execute("SELECT * FROM users WHERE name = \'" + name + "\'")\n'
        "    return cursor.fetchall()\n"
    )
    VULN_LINE = '    cursor.execute("SELECT * FROM users WHERE name = \'" + name + "\'")\n'
    FIX_LINE = '    cursor.execute("SELECT * FROM users WHERE name = ?", (name,))\n'

    finding = FindingRef(scanner="CustomRules", rule_id="sql-injection-2",
                         file_path="app/db.py", start_line=4, end_line=4)

    GOOD_JSON = json.dumps({
        "analysis": "string concatenation in SQL",
        "explanation": "parameterized query",
        "edits": [{"search": VULN_LINE, "replace": FIX_LINE}],
        "confidence": "high",
    })
    BROKEN_JSON = json.dumps({
        "analysis": "x", "explanation": "x",
        "edits": [{"search": VULN_LINE, "replace": FIX_LINE.replace("(name,))", "(name,")}],
    })
    UNRELATED_JSON = json.dumps({
        "analysis": "x", "explanation": "x",
        "edits": [{"search": "    return cursor.fetchall()\n", "replace": "    return list(cursor)\n"}],
    })


    def gen_from_map(mapping):
        def _gen(model, messages):
            return mapping.get(model, "not json at all")
        return _gen


    # --- 1. good patch verifies ------------------------------------------------
    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=gen_from_map({"m1": GOOD_JSON}), models=["m1"],
                         finding_message="sql injection", vulnerability_type="SQL Injection")
    check("pipeline: good patch verified", r.status == "verified", f"{r.status} {r.error}")
    check("pipeline: confidence high", r.confidence == "high", r.confidence)
    check("pipeline: diff produced", "-" in r.diff and "+" in r.diff, r.diff[:80])
    check("pipeline: model used", r.model_used == "m1", r.model_used)

    # --- 2. broken then repaired -----------------------------------------------
    calls = {"n": 0}


    def gen_repair(model, messages):
        calls["n"] += 1
        if "rejected" in messages[-1]["content"]:
            return GOOD_JSON
        return BROKEN_JSON


    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=gen_repair, models=["m1"])
    check("pipeline: repair loop recovers", r.status == "verified", f"{r.status} {r.error}")
    check("pipeline: repair took 2 attempts", r.attempts == 2, str(r.attempts))

    prompts = []


    def repeat_then_repair(model, messages):
        prompts.append(messages[-1]["content"])
        return BROKEN_JSON if model == "m1" else GOOD_JSON


    with patch("backend.AI_fix.pipeline.verify_patch", wraps=verify_patch) as verify:
        r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                             generate=repeat_then_repair, models=["m1", "m2"], max_repairs=1)
        check("pipeline: skip duplicate rejection but verify changed patch",
              r.status == "verified" and r.attempts == 3 and verify.call_count == 2)
        check("pipeline: next model sees failed code and syntax feedback",
              "Rejected replacements" in prompts[-1] and "syntax=fail" in prompts[-1]
              and "Identical patch" in prompts[-1])


    # --- 3. never fixes -> no_fix ----------------------------------------------
    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=gen_from_map({"m1": UNRELATED_JSON}), models=["m1"])
    check("pipeline: unfixable -> no_fix", r.status == "no_fix", f"{r.status} {r.error}")

    # --- 4. escalate to second model -------------------------------------------
    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=gen_from_map({"m2": GOOD_JSON}), models=["m1", "m2"])
    check("pipeline: escalates to m2", r.status == "verified" and r.model_used == "m2", r.model_used)

    # --- 5. critic path is disabled ---------------------------------------------
    generator_calls = []


    def generator_without_critic(model, messages):
        generator_calls.append(model)
        return GOOD_JSON


    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=generator_without_critic, models=["m1"])
    check("pipeline: no critic call", r.status == "verified" and generator_calls == ["m1"],
          f"status={r.status} calls={generator_calls}")
    check("pipeline: critic marked disabled", r.critic.get("status") == "disabled", str(r.critic))

    # --- 6. garbage model output -> no_fix (never raises) ----------------------
    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=lambda m, msgs: "totally not json", models=["m1"])
    check("pipeline: garbage -> no_fix", r.status == "no_fix", r.status)

    # --- 7. per-finding cap ----------------------------------------------------
    lim = CallLimiter(per_finding_max=1, per_user_per_min=100)
    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=lambda m, msgs: BROKEN_JSON, models=["m1"],
                         limiter=lim, finding_key="f1", user_key="u1")
    check("pipeline: per-finding cap -> rate_limited", r.status == "rate_limited", r.status)

    # --- 8. guardrails: unrelated far-away change rejected ---------------------
    far = ("import sqlite3\n" + "\n".join(f"# filler {i}" for i in range(100)) +
           "\n" + VULN_LINE + "\n    return cursor.fetchall()\n")
    far_patched = far.replace("# filler 0\n", "# CHANGED\n")
    far_finding = FindingRef(scanner="CustomRules", rule_id="sql-injection-2",
                             file_path="app/db.py", start_line=102, end_line=102)
    g = validate_patch(far, far_patched, "app/db.py", far_finding)
    check("guardrails: far change rejected", not g.ok and any("outside" in p for p in g.problems), str(g.problems))

    # --- 9. scrub_secrets ------------------------------------------------------
    s = scrub_secrets('api_key = "sk-abcdefghijklmnopqrstuvwxyz1234"\ntoken="ghp_' + "a" * 36 + '"')
    check("scrub: sk- removed", "sk-abcdefghijklmnopqrstuvwxyz1234" not in s, s)
    check("scrub: ghp_ removed", "ghp_" + "a" * 36 not in s, s)

    # --- 10. build_context python enclosing function ---------------------------
    ctx = build_context(PY_ORIG, "app/db.py", finding)
    check("context: finds enclosing function", "get_user" in ctx.snippet, ctx.snippet[:60])

    # --- 11. generator pool > 2 (escalate to the third model) ------------------
    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=gen_from_map({"m3": GOOD_JSON}), models=["m1", "m2", "m3"])
    check("pipeline: escalates across a 3-model pool",
          r.status == "verified" and r.model_used == "m3", f"{r.status} {r.model_used}")


    # --- 12. CRLF source normalised (Windows working copies) -------------------
    CRLF_ORIG = PY_ORIG.replace("\n", "\r\n")
    r = run_fix_pipeline(full_code=CRLF_ORIG, file_path="app/db.py", finding=finding,
                         generate=gen_from_map({"m1": GOOD_JSON}), models=["m1"],
                         finding_message="sql injection", vulnerability_type="SQL Injection")
    check("pipeline: CRLF source verifies (no false whole-file change)",
          r.status == "verified", f"{r.status} guardrails={r.guardrails} err={r.error}")

    # --- 13. Guardrails are EOL-agnostic ---------------------------------------
    CRLF_ORIG = PY_ORIG.replace("\n", "\r\n")
    LF_PATCHED = PY_ORIG.replace(VULN_LINE, FIX_LINE)
    g = validate_patch(CRLF_ORIG, LF_PATCHED, "app/db.py", finding)
    check("guardrails: CRLF original vs LF patched counts only the real change",
          g.ok and g.stats.get("changed_lines") == 2,
          f"ok={g.ok} stats={g.stats} problems={g.problems}")

    # --- 14. provider pacing + 429 cooldown parsing ----------------------------
    class _FakeResp:
        def __init__(self, headers=None, payload=None, text=""):
            self.headers = headers or {}
            self._payload = payload
            self.text = text

        def json(self):
            if self._payload is None:
                raise ValueError("no json")
            return self._payload


    monkeypatch.setenv("AI_FIX_MIN_CALL_INTERVAL_S", "0.3")
    _t0 = time.monotonic()
    _pace_provider_calls()   # first call: nothing to wait for
    _pace_provider_calls()   # second call: must wait out the interval
    _elapsed = time.monotonic() - _t0
    os.environ.pop("AI_FIX_MIN_CALL_INTERVAL_S", None)
    check("pipeline: paces provider calls (per-account request cap)",
          _elapsed >= 0.2, f"elapsed={_elapsed:.2f}s")
    check("pipeline: no interval configured -> no pacing",
          _min_call_interval() == 0.0)

    check("pipeline: reads Retry-After header",
          _retry_after_seconds(_FakeResp(headers={"Retry-After": "42"})) == 42.0)
    check("pipeline: parses 'Retry in Ns' from 429 body",
          _retry_after_seconds(_FakeResp(payload={"error": {"message": (
              "Rate limit exceeded. Max 5 requests per minute for this account. "
              "Retry in 54s.")}})) == 54.0)
    check("pipeline: unknown 429 body -> None",
          _retry_after_seconds(_FakeResp(payload={"error": {"message": "nope"}})) is None)

    # --- 15. account-level provider failure aborts the cascade -----------------
    def _billing_gen(model, messages):
        raise ProviderBillingError("Daily check-in required to use free models.")


    r = run_fix_pipeline(full_code=PY_ORIG, file_path="app/db.py", finding=finding,
                         generate=_billing_gen, models=["m1", "m2", "m3"])
    check("pipeline: account-level 402 aborts instead of burning the pool",
          r.status == "no_fix" and r.attempts == 1 and "check-in" in r.error,
          f"status={r.status} attempts={r.attempts} err={r.error}")

    assert not [r for r in results if r[0] == "FAIL"]
