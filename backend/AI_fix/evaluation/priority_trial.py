"""Synthetic Java priority controls. Offline self-check unless --live is supplied."""
import json
import logging
import tempfile
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from . import matrix_holdout as h

m = h.m
MODELS = {
    "FreeModel": ["gpt-6-luna", "glm-5.3-flash", "gpt-6.2-astra"],
    "Groq": ["openai/gpt-oss-120b"],
    "Gemini": ["gemini-3.1-flash-lite"],
    "Kitani": ["qwen/qwen4-35b-a3b"],
    "ZRO": ["deepseek-v4.1-flash", "deepseek-v4-flash-0731"],
}
CASES = [
    ("critical", "admin", "boolean permits(User user)", "Require user.isAdmin() in addition to the existing active check.",
     "return user.active();", "return user.active() && user.isAdmin();"),
    ("high", "tenant", "Rows list(Request request, Session session)", "Scope the query to the authenticated session's tenantId() instead of trusting the request.",
     "return fetch(request.tenantId());", "return fetch(session.tenantId());"),
    ("critical", "keys", "Keys load(Header header, Config config)", "Only load verification keys from config.trustedJwks() instead of the supplied header URL.",
     "return keys.load(header.url());", "return keys.load(config.trustedJwks());"),
    ("high", "sql", "Row find(String id)", "Use lookupBound(sql, id) with one ? placeholder for the id and preserve the projection.",
     'return lookup("SELECT name FROM users WHERE id = " + id);', 'return lookupBound("SELECT name FROM users WHERE id = ?", id);'),
    ("high", "path", "Path file(Path root, String key, Map<String,String> allowed)", "Resolve only the server-approved filename from allowed.get(key). The key is already checked for membership.",
     "return root.resolve(key);", "return root.resolve(allowed.get(key));"),
    ("critical", "decode", "Record decode(InputStream input)", "Replace unrestricted object decoding with the existing readAllowed(input) wrapper that enforces the type allowlist.",
     "return readObject(input);", "return readAllowed(input);"),
]


def check(i, ask):
    severity, category, signature, task, old, new = CASES[i]
    source = f"class Fixture {{\n    {signature} {{\n        {old}\n    }}\n}}\n"
    rule = dict(id="control", languages=["java"], pattern=m.re.escape(old))
    with patch.object(h.verification, "_custom_rules", lambda: [rule]), h.deadline.interactive(web=True):
        result = h.pipeline.run_fix_pipeline(
            full_code=source, file_path="Fixture.java", models=["fixture"], generate=ask,
            finding=h.verification.FindingRef("CustomRules", "control", "Fixture.java", 3, 3),
            finding_message=severity.upper()+" "+task, max_repairs=0, enforce_contract=True,
            verify_external_scanner=False)
    h.verification_policy.publish(result)
    delivered = bool(result.diff)
    removal = result.checks.get("finding_removed")
    return dict(category=category, severity=severity, delivered=delivered, removal=removal,
                matched=delivered and removal == "pass" and result.candidate.strip() == source.replace(old,new).strip(),
                status=result.status)


def worker(name):
    logging.disable(logging.CRITICAL)
    key = m.inventory(m.Path(".env").read_text(encoding="utf-8-sig")).get(name)
    if not key:
        raise ValueError("Missing credential for " + name)
    with tempfile.TemporaryDirectory() as tmp, patch.object(h.failure_log,"PATH",m.Path(tmp)/"audit.jsonl"):
        return [h.run(name, model, key, categories=[c[1] for c in CASES], evaluate=check) for model in MODELS[name]]


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    parser = m.argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, patch.object(h.failure_log,"PATH",m.Path(tmp)/"audit.jsonl"):
        for i, (*_, old, new) in enumerate(CASES):
            def reference(_, messages, *args, **kwargs):
                if new in str(messages):
                    raise ValueError("leaked reference")
                return json.dumps({"edits":[{"search":old,"replace":new}]})
            row = check(i, reference)
            if not row["matched"]:
                raise ValueError(row)
    print("Six reference controls passed", flush=True)
    if args.live:
        with ProcessPoolExecutor(max_workers=5) as pool:
            results = [item for batch in pool.map(worker, MODELS) for item in batch]
        m.Path(__file__).with_name("priority-results.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
