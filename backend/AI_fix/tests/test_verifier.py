import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from backend.AI_fix.verification import (
    FindingRef, apply_edits, verify_patch, check_syntax, scan_custom,
)


def test_syntax_failure_skips_rescans(monkeypatch):
    """A syntax failure must not launch custom or Semgrep verification."""
    import backend.AI_fix.verification as verification

    calls = []
    monkeypatch.setattr(verification, "check_finding_removed",
                        lambda *args: calls.append("finding") or verification.Check("finding_removed"))
    monkeypatch.setattr(verification, "check_no_new_findings",
                        lambda *args: calls.append("custom") or verification.Check("no_new_findings"))
    result = verification.verify_patch("x = 1\n", "x = (\n", "bad.py",
                                       verification.FindingRef(rule_id="r", file_path="bad.py"))
    assert result.checks == {"syntax": "fail"}
    assert calls == []


def test_semgrep_rule_extraction_does_not_fallback_to_master(monkeypatch):
    """An unavailable fired rule skips Semgrep instead of scanning the master."""
    import backend.AI_fix.verification as verification

    monkeypatch.setattr(verification, "_SEMGREP_AVAILABLE", True)
    monkeypatch.setattr(verification, "_single_rule_yaml", lambda *args: None)
    assert verification.semgrep_findings("class A {}\n", "A.java", rule_id="missing") is None


PASS, FAIL = "PASS", "FAIL"


def test_verifier_regressions(monkeypatch):
    results = []


    def check(name, cond, extra=""):
        results.append((PASS if cond else FAIL, name, extra))


    PY_ORIG = (
        "import sqlite3\n"
        "\n"
        "def get_user(cursor, name):\n"
        '    cursor.execute("SELECT * FROM users WHERE name = \'" + name + "\'")\n'
        "    return cursor.fetchall()\n"
    )

    PY_FIXED = PY_ORIG.replace(
        '    cursor.execute("SELECT * FROM users WHERE name = \'" + name + "\'")\n',
        '    cursor.execute("SELECT * FROM users WHERE name = ?", (name,))\n',
    )

    finding = FindingRef(scanner="CustomRules", rule_id="sql-injection-2",
                         file_path="app/db.py", start_line=4, end_line=4)

    # Sanity: the rule really fires on the original
    hits = [f for f in scan_custom(PY_ORIG, "app/db.py") if f["rule_id"] == "sql-injection-2"]
    check("baseline: sql-injection-2 fires on original", len(hits) == 1, str(hits))

    # --- 1. good patch passes every check -------------------------------------
    r = verify_patch(PY_ORIG, PY_FIXED, "app/db.py", finding)
    check("good patch verifies", r.ok, str(r.to_check_dict()))
    check("good patch: finding_removed=pass", r.checks.get("finding_removed") == "pass")
    check("good patch: syntax=pass", r.checks.get("syntax") == "pass")
    check("good patch: no_new_findings=pass", r.checks.get("no_new_findings") == "pass")

    # --- 2. syntax-broken patch fails -----------------------------------------
    broken = PY_FIXED.replace('(name,))', '(name,')  # drop a closing paren
    r = verify_patch(PY_ORIG, broken, "app/db.py", finding)
    check("syntax-broken patch fails", not r.ok and r.checks["syntax"] == "fail", r.details.get("syntax", ""))

    # --- 3. patch that leaves the vulnerability fails -------------------------
    leaves = PY_ORIG.replace("    return cursor.fetchall()\n", "    return list(cursor)\n")
    r = verify_patch(PY_ORIG, leaves, "app/db.py", finding)
    check("patch leaving vuln fails", not r.ok and r.checks["finding_removed"] == "fail",
          r.details.get("finding_removed", ""))

    # --- 4. patch that introduces a NEW vulnerability fails -------------------
    adds_new = PY_FIXED.replace("    return cursor.fetchall()\n",
                                "    eval(name)\n    return cursor.fetchall()\n")
    r = verify_patch(PY_ORIG, adds_new, "app/db.py", finding)
    check("patch adding new vuln fails", not r.ok and r.checks["no_new_findings"] == "fail",
          r.details.get("no_new_findings", ""))

    # --- 5. TypeScript syntax + XSS --------------------------------------------
    TS_ORIG = (
        "const el = document.getElementById('out');\n"
        'el.innerHTML = "<b>" + userInput + "</b>";\n'
    )
    TS_FIXED = (
        "const el = document.getElementById('out');\n"
        "el.textContent = userInput;\n"
    )
    ts_finding = FindingRef(scanner="CustomRules", rule_id="xss-1", file_path="src/App.tsx",
                            start_line=2, end_line=2)
    r = verify_patch(TS_ORIG, TS_FIXED, "src/App.tsx", ts_finding)
    check("ts good patch verifies", r.ok, str(r.to_check_dict()))

    ts_broken = "const el = document.getElementById('out'\nel.innerHTML = x;\n"
    check("ts syntax check catches error", check_syntax(ts_broken, "src/App.tsx").status == "fail")

    # --- 6. apply_edits: search/replace behaviour -----------------------------
    patched, err = apply_edits(PY_ORIG, [{
        "search": '    cursor.execute("SELECT * FROM users WHERE name = \'" + name + "\'")\n',
        "replace": '    cursor.execute("SELECT * FROM users WHERE name = ?", (name,))\n',
    }])
    check("apply_edits good search/replace", patched == PY_FIXED and err is None, str(err))

    patched, err = apply_edits(PY_ORIG, [{"search": "def get_user(cursor, name):", "replace": "def get_user(cursor, name):  # x"}])
    check("apply_edits single-line", err is None and "# x" in (patched or ""), str(err))

    patched, err = apply_edits(PY_ORIG, [{"search": "cursor", "replace": "c"}])
    check("apply_edits rejects ambiguous", patched is None and err and "matches" in err, str(err))

    patched, err = apply_edits(PY_ORIG, [{"search": "no such text here", "replace": "x"}])
    check("apply_edits rejects not-found", patched is None and err and "not found" in err, str(err))

    # trailing-whitespace tolerance (model dropped a trailing space)
    orig_ws = "def f():\n    return 1   \n"
    patched, err = apply_edits(orig_ws, [{"search": "    return 1\n", "replace": "    return 2\n"}])
    check("apply_edits tolerates trailing whitespace", patched == "def f():\n    return 2\n", str(err))

    # --- report ---------------------------------------------------------------
    assert not [r for r in results if r[0] == "FAIL"]
