"""Independent synthetic single-edit checks for the leading routes."""
import ast
import json
import tempfile
from unittest.mock import patch

from .. import deadline, failure_log, pipeline, verification, verification_policy
from . import matrix as m

# Each case includes known valid behavior as well as a required safety condition.
FIXTURES = [
    ("session", "Set idle expiry to 15 minutes while keeping the call and return value.",
     "s.set_timeout(-1)", "s.set_timeout(900)"),
    ("html", "Encode only user text with html.escape while keeping the bold label and surrounding tags.",
     'return "<b>" + name + "</b>"', 'return "<b>" + html.escape(name) + "</b>"'),
    ("sql", "Bind the name using sqlite ? and a one-element tuple. Keep the SQL projection unchanged.",
     'return db.execute("SELECT id FROM records WHERE name=%s" % name)',
     'return db.execute("SELECT id FROM records WHERE name=?", (name,))'),
    ("auth", "Keep the existing active account condition and additionally require user.is_admin.",
     "return user.active", "return user.active and user.is_admin"),
    ("path", "Resolve the name with the existing allowed mapping by key before joining with root.",
     "return root / name", "return root / allowed[name]"),
    ("config", "Disable debug mode without changing the other arguments.",
     'return serve(debug=True, host="localhost")', 'return serve(debug=False, host="localhost")'),
]
SIGNATURES = ["s", "name", "db, name", "user", "root, name, allowed", "serve"]


def check(i, ask):
    category, task, old, new = FIXTURES[i]
    source = f"import html\n\ndef handle({SIGNATURES[i]}):\n    {old}\n"
    if i == 0:
        source += "    return s\n"
    rule = dict(id="control", languages=["python"], pattern=m.re.escape(old) + r"\s*$")
    with patch.object(verification, "_custom_rules", lambda: [rule]), deadline.interactive(web=True):
        result = pipeline.run_fix_pipeline(
            full_code=source, file_path="fixture.py", models=["fixture"], generate=ask,
            finding=verification.FindingRef("CustomRules", "control", "fixture.py", 4, 4),
            finding_message=task, max_repairs=0, enforce_contract=True, verify_external_scanner=False)
    verification_policy.publish(result)
    reference = source.replace(old, new)
    match = bool(result.diff) and ast.dump(ast.parse(result.candidate)) == ast.dump(ast.parse(reference))
    return dict(category=category, matched=match, delivered=bool(result.diff),
                removal=result.checks.get("finding_removed"), status=result.status)


def run(name, model, key, *, categories=None, evaluate=check):
    if model not in m.ROUTES[name]:
        raise ValueError
    rows = []
    with m.httpx.Client(trust_env=False, follow_redirects=False) as client:
        if categories is None:
            categories = [case[0] for case in FIXTURES]
        for i, category in enumerate(categories):
            calls = []
            def ask(_, messages, *args, **kwargs):
                if calls or len(json.dumps(messages)) > 12000:
                    raise ValueError("trial cap")
                calls.append("transport")
                payload = dict(model=model, temperature=0, max_tokens=1024, messages=messages)
                if name == "Apinex" and model == pipeline.APINEX_FREE_MODEL:
                    payload.update(response_format={"type": "json_object"}, thinking={"type": "disabled"})
                response = client.post(m.BASES[name]+"/chat/completions", headers=m.headers(key),
                                       json=payload, timeout=35)
                calls[0] = response.status_code
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"]
            start = m.monotonic()
            try:
                row = evaluate(i, ask)
            except Exception as error:
                row = dict(category=category, status=type(error).__name__, matched=False)
            row.update(http=calls[0] if calls else None, seconds=round(m.monotonic()-start,3))
            rows.append(row)
            if calls != [200]:
                break
    print(name, model, sum(r["matched"] for r in rows), len(rows), flush=True)
    return dict(provider=name, model=model, rows=rows)


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    parser = m.argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    keys = m.inventory(m.Path(".env").read_text(encoding="utf-8-sig"))
    choices = [("Kitani",1), ("ZRO",0), ("ZRO",1), ("FreeModel",1), ("Gemini",0), ("Groq",0)]
    def one(pair):
        n, j = pair
        return run(n,m.ROUTES[n][j],keys[n])
    # Each fixture temporarily replaces the process-wide scanner rules.
    with tempfile.TemporaryDirectory() as tmp, patch.object(failure_log,"PATH",m.Path(tmp)/"audit.jsonl"):
        result = [one(pair) for pair in choices]
    m.Path(__file__).with_name("phase101-holdout.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
