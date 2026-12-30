"""Opt-in synthetic generation with real source checks. Do not execute provider output."""
import argparse
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import matrix_holdout as h
from .phase104 import CASES, fixture

TASKS = {
    "session": "Use the already-authenticated Principal argument as the source for the session user. Preserve the session key.",
    "sort": "Only id and name are valid sort keys. Reject unsupported keys and preserve the projection and sort.",
    "upload": "The private trusted root allows fresh generated filenames. Store the upload under a unique name and return the stored file.",
}


def check(index, ask):
    name = list(CASES)[index]
    rule, source, _ = fixture(name)
    line = 4 if name == "session" else 3
    with h.deadline.interactive(web=True, background=True):
        result = h.pipeline.run_fix_pipeline(
            full_code=source, file_path="Fixture.java", cwe=CASES[name][1], severity="HIGH",
            models=["fixture"], generate=ask, finding_message=TASKS[name],
            finding=h.verification.FindingRef("Semgrep", rule, "Fixture.java", line, line),
            max_repairs=0, enforce_contract=True, verify_external_scanner=True)
    h.verification_policy.publish(result)
    passed = bool(result.diff) and all(result.checks.get(k)=="pass"
        for k in ("syntax","source_contract","finding_removed","no_new_findings"))
    return dict(category=name, matched=passed, status=result.status, checks=result.checks,
                outcomes=[a["outcome"] for a in result.attempt_history])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.parse_args()
    logging.disable(logging.CRITICAL)
    keys = h.m.inventory(Path(".env").read_text(encoding="utf-8-sig"))
    choices = [("Kitani","qwen/qwen4-35b-a3b"), ("Apinex","free/deepseek-v4.1-flash"),
               ("FreeModel","gpt-6-luna")]
    with TemporaryDirectory() as tmp, patch.object(h.failure_log, "PATH", Path(tmp)/"audit.jsonl"):
        results = [h.run(name, model, keys[name], categories=list(CASES), evaluate=check)
                   for name, model in choices if keys.get(name)]
    Path(__file__).with_name("phase104-trial.json").write_text(json.dumps(results,indent=2),encoding="utf8")
