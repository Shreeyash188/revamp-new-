import pytest
from backend.AI_fix import deadline, semgrep_evidence, verification
from backend.AI_fix.evaluation import remediation as bench
from backend.AI_fix.repair import strategies
from backend.AI_fix.guardrails import validate_patch


def test_replay():
    report = bench.run()
    cases = {r["id"]: r for r in report["rows"]}
    assert report["dataset"] == "61b91e5e93840b300338d007f5b4f302acc68666f33d4e1ace8800c3e0b82233"
    assert not any(cases[k]["delivered"] for k in ("unwrap", "broken", "manual"))
    assert all(cases[k]["removed"] for k in ("html", "sql", "related", "retry", "access"))
    assert report["metrics"]["false_verification"] is None
    assert report["metrics"]["cost_per_independent_fix"] is None
    assert report["metrics"]["repair_recovery"] == 1


@pytest.mark.parametrize("expr,allowed", [("name", False), ("name.get()", False),
                                         ("Encode.forHtml(name)", True)])
def test_output(expr, allowed):
    src = 'class X { Object f(String name) { return b.output("<b>" + name + "</b>"); } }'
    ref = verification.FindingRef("Semgrep", "tainted-html-string-responsebody", "X.java", 1, 1)
    assert validate_patch(src, src.replace('"<b>" + name + "</b>"', expr), "X.java", ref).ok == allowed


@pytest.mark.parametrize("rule,hint", [("tainted-session-from-http-request", "session"),
                                        ("tainted-url-host", "trusted"),
                                        ("objectinputstream-deserialization-spring", "signature")])
def test_guidance(rule, hint):
    ref = verification.FindingRef("Semgrep", rule, "X.java", 1, 1)
    assert hint in strategies.java_flow_guidance("X.java", ref, "", "return result;").lower()


def test_retry_timeout():
    assert semgrep_evidence.rule_timeout() == 10
    with deadline.interactive(web=True, background=True):
        assert semgrep_evidence.rule_timeout() == 10
        with semgrep_evidence.retry_scan():
            assert semgrep_evidence.rule_timeout() == 20
        assert semgrep_evidence.rule_timeout() == 10



def test_paired_controls():
    import json
    from copy import deepcopy
    before, after = [json.loads((bench.ROOT / f"phase8-{name}.json").read_text(encoding="utf-8-sig"))
                     for name in ("before", "after")]
    report = bench.compare(before, after)
    assert not report["eligible"]
    assert report["removal_changes"] == {"unwrap": "lost"}
    assert "unwrap" not in report["blockers"]
    for field in ("mode", "dataset", "settings", "model", "provider"):
        with pytest.raises(ValueError):
            bench.compare(before, dict(after, **{field: "different"}))
    changed = deepcopy(after)
    changed["rows"][0]["functional"] = False
    assert "negative control failed" in bench.compare(before, changed)["blockers"]["sql"]
    with pytest.raises(ValueError):
        bench.compare(before, dict(after, rows=after["rows"][:-1]))


def test_audited_metrics_exclude_unknowns():
    base = dict(seconds=1, generated=True, applied=True, delivered=True, removed=True,
                retried=False, functional=True, verified=True, failure=None, cost=2)
    rows = [dict(base, id=str(i), independent=x) for i, x in enumerate([False, True, None])]
    result = bench.summarize(rows)
    assert result["false_verification"] == 0.5
    assert result["cost_per_independent_fix"] == 6
    assert result["repair_recovery"] is None
    with pytest.raises(ValueError):
        bench.summarize(rows + rows)
