"""Compare role wiring on identical synthetic cases. No model-quality rankings."""
import json
import logging
from unittest.mock import patch

from .. import roles, verification
from . import scale


def run(variants=20):
    if not 1 <= variants <= 100:
        raise ValueError("variants outside 1..100")
    arms = {}
    for arm in ("direct", "planner", "review"):
        stats = arms[arm] = dict(plans=0, reviews=0, contract_rejections=0, failures=[],
                                 public_unverified=0, public_no_fix=0, backup_calls=0)

        def plan(*args):
            stats["plans"] += 1
            return json.dumps(dict(cause="Fixture", strategy="Make a minimal correction",
                                   preserve="Preserve the interface", test="Check boundary values"))

        def review(*args):
            stats["reviews"] += 1
            return '{"decision":"approve","concerns":[]}'

        def scan(text, *args, **kwargs):
            return [{"line": 2, "rule_id": scale.JINJA_AUTOESCAPE}] if "autoescape=False" in text else []

        settings = dict(AI_FIX_GENERATION_MODE="simple", AI_FIX_SMART_ROUTING="1",
                        AI_FIX_RETRY_POLICY="focused", AI_FIX_PROMPT_V2="1", AI_FIX_LOCAL_REPAIRS="1")
        with scale.scenario_settings(settings), patch.object(verification, "semgrep_findings", scan):
            for name in scale.SCENARIOS:
                for i in range(variants):
                    flow = roles.Flow(("deepseek-fixture", plan) if arm != "direct" else None,
                                      ("glm-fixture", review) if arm == "review" else None)
                    _, public, backups, mismatch, errors = scale.trial(name, i, scale.fixture(name, i), flow=flow)
                    stats["public_" + public] += 1
                    stats["backup_calls"] += backups
                    if name == "partial" and not errors:
                        stats["contract_rejections"] += 1
                    if errors or mismatch:
                        stats["failures"].append([name, i, errors, mismatch])
    return dict(mode="scripted", approved=False, n=variants*len(arms)*len(scale.SCENARIOS), arms=arms)


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    report = run()
    print(json.dumps(report, indent=2))
    raise SystemExit(int(any(row["failures"] for row in report["arms"].values())))
