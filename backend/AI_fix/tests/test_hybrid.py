"""Phase 5 offline controls. Only fixed, authored fixture code runs here."""
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, pipeline, verification, verification_policy
from backend.AI_fix.repair import local

MISSING = "python.jinja2.security.audit.missing-autoescape-disabled.missing-autoescape-disabled"
DEBUG = "python.flask.security.audit.debug-enabled.debug-enabled"
HTML = 'import jinja2\nenv = jinja2.Environment(loader=jinja2.DictLoader({"a.html": "Hi {{ name }}"}))\n'
APP = 'import flask\napp = flask.Flask(__name__)\nif __name__ == "__main__":\n    app.run(debug=True)\n'


def finding(rule, line, end=None):
    return verification.FindingRef("Semgrep", rule, "app.py", line, end or line)


@pytest.mark.parametrize("source,rule,line,old,new", [
    (HTML, MISSING, 2, "loader=", "autoescape=True, loader="),
    (APP, DEBUG, 4, "debug=True", "debug=False"),
])
def test_local_delivery(monkeypatch, source, rule, line, old, new):
    fixed = source.replace(old, new)
    scan = Mock(side_effect=lambda text, *a, **k: [{"line": line, "rule_id": rule}] if text == source else [])
    monkeypatch.setattr(verification, "semgrep_findings", scan)
    monkeypatch.setenv("AI_FIX_LOCAL_REPAIRS", "1")
    provider = Mock(return_value='{"action":"defer","reason":"fixture"}')
    with deadline.interactive(web=True, background=True):
        result = pipeline.run_fix_pipeline(
            full_code=source, file_path="app.py", finding=finding(rule, line),
            generate=provider, models=["test"], enforce_contract=True, verify_external_scanner=True)
    assert provider.call_count == result.attempts == 0
    assert result.candidate == fixed and result.patch_strategy == "deterministic"
    assert sorted(c.args[0] for c in scan.call_args_list if c.kwargs.get("rule_id") == rule) == sorted([source, fixed])
    assert result.checks["finding_removed"] == "pass"
    assert ("Flask" in result.explanation) == (rule == DEBUG)
    verification_policy.publish(result)
    assert result.status == "unverified"  # No isolated project run.
    if rule == MISSING:
        scope = {}
        exec(fixed, scope)
        render = scope["env"].get_template("a.html").render
        assert render(name="Reader") == "Hi Reader"
        assert render(name="<text>") == "Hi &lt;text&gt;"
    else:
        import sys
        flask = Mock()
        monkeypatch.setitem(sys.modules, "flask", flask)
        exec(fixed, {"__name__":"__main__"})
        flask.Flask.assert_called_once_with("__main__")
        flask.Flask.return_value.run.assert_called_once_with(debug=False)


@pytest.mark.parametrize("source,rule,line", [
    (HTML.replace(".html", ".txt"), MISSING, 2),
    (HTML.replace('"Hi {{ name }}"', "template"), MISSING, 2),
    (HTML.replace("env =", "setattr(jinja2, 'Environment', fake)\nenv ="), MISSING, 3),
    (HTML.replace("loader=", "autoescape=False, loader="), MISSING, 2),
    (HTML.replace("loader=", "**opts, loader="), MISSING, 2),
    (HTML.replace("loader=", "value, loader="), MISSING, 2),
    (HTML.replace("env =", "jinja2 = fake\nenv ="), MISSING, 3),
    (APP.replace("flask.Flask", "other.Factory"), DEBUG, 4),
    (APP.replace("debug=True", "debug=flag"), DEBUG, 4),
    (APP.replace("debug=True", "debug=True, use_debugger=True"), DEBUG, 4),
    (APP.replace("debug=True", "debug=True, **opts"), DEBUG, 4),
    (APP.replace("    app.run", "    app = other\n    app.run"), DEBUG, 5),
    (APP.replace("    app.run", "    app.run = mock\n    app.run"), DEBUG, 5),
    (APP, DEBUG, 2), (APP, MISSING, 4), (HTML, "unknown", 2),
])
def test_ambiguous_inputs(source, rule, line):
    assert local.candidate(source, "app.py", finding(rule, line)) is None


def test_uncertain_templates_require_review(monkeypatch):
    import json
    source = HTML.replace(".html", ".txt")
    line = source.splitlines()[1]
    provider = Mock(return_value=json.dumps({"edits":[{"search":line, "replace":line.replace(
        "loader=", "autoescape=True, loader=")}]}))
    monkeypatch.setattr(verification, "semgrep_findings", lambda text, *a, **k:
                        [{"line":2,"rule_id":MISSING}] if text == source else [])
    result = pipeline.run_fix_pipeline(full_code=source, file_path="app.py", finding=finding(MISSING, 2),
        generate=provider, models=["test"], verify_external_scanner=True, enforce_contract=True, max_repairs=0)
    provider.assert_called_once()
    assert result.status == "unverified" and result.checks["source_contract"] == "review_required"


def test_local_rejection_cannot_be_published(monkeypatch):
    monkeypatch.setattr(verification, "semgrep_findings", lambda *a, **k: [{"line":2,"rule_id":MISSING}])
    provider = Mock(return_value='{"action":"defer","reason":"fixture"}')
    result = pipeline.run_fix_pipeline(full_code=HTML, file_path="app.py", finding=finding(MISSING, 2),
        generate=provider, models=["test"], verify_external_scanner=True, max_repairs=0)
    assert result.attempt_history[0]["outcome"] == "verification"
    assert result.status == "no_fix" and not result.diff


def test_rule_scope_and_multiline_anchor():
    ref = finding(MISSING, 2, 4)
    source = HTML.replace("(loader=", "(\n    loader=").replace("))\n", ")\n)\n")
    edit = local.candidate(source, "app.py", ref)
    assert edit["anchor"] == 3 and edit["replace"].startswith("    autoescape=True, loader=")
    assert local.candidate(source, "other.py", ref) is None
    ref.scanner = "CustomRules"
    assert local.candidate(source, "app.py", ref) is None
