"""Offline structural selection fixtures and same-edit comparisons."""
import json
import logging
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from backend.AI_fix import pipeline, routes, telemetry, verification
from backend.AI_fix.context import budget

PAD = "\n" * 65
CASES = [
    ("java", "src/X.java", "class X {\n    static final boolean DEFAULT = true;\n",
     "    boolean unrelated() { return false; }\n", "    boolean run() {\n",
     "        boolean enabled = false;", "        return enabled && DEFAULT;\n    }\n}"),
    ("python", "src/x.py", "DEFAULT = True\n", "def unrelated(): return False\n",
     "def run():\n", "    enabled = False", "    return enabled and DEFAULT"),
    ("javascript", "src/x.js", "const DEFAULT = true;\n", "function unrelated(){return false;}\n",
     "export function run() {\n", "    const enabled = false;", "    return enabled && DEFAULT;\n}"),
    ("typescript", "src/x.ts", "const DEFAULT: boolean = true;\n", "function unrelated(){return false;}\n",
     "export const run = (): boolean => {\n", "    const enabled = false;", "    return enabled && DEFAULT;\n};"),
]


@pytest.mark.parametrize("language,path,prefix,other,signature,line,tail", CASES, ids=[c[0] for c in CASES])
def test_distant_declarations_and_same_edit(monkeypatch, language, path, prefix, other, signature, line, tail):
    source = prefix + PAD + other + signature + line + "\n" + tail
    n = source.splitlines().index(line) + 1
    ref = verification.FindingRef("CustomRules", "fixture", path, n, n)
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "fixture", "languages": [language], "pattern": "enabled = false"},
    ])
    edit = {"search": line, "replace": line.replace("false", "true").replace("False", "True")}
    prompts = []

    def generate(model, messages):
        prompts.append(messages[-1]["content"])
        return json.dumps({"edits": [edit]})

    results = []
    for mode in ("legacy", "structural"):
        monkeypatch.setenv("AI_FIX_CONTEXT_" + language.upper(), mode)
        result = pipeline.run_fix_pipeline(full_code=source, file_path=path, finding=ref,
                                           generate=generate, models=["fixture"], max_repairs=0)
        assert result.status == "verified", result.error
        assert result.fixed_code == edit["replace"]
        results.append(result.diff)
    assert results[0] == results[1]
    assert prefix.strip().splitlines()[-1] not in prompts[0]
    assert prefix.strip().splitlines()[-1] in prompts[1]
    assert "unrelated" not in prompts[1] and signature.strip() in prompts[1]
    assert f">> {n:5d} | {line}" in prompts[1]


def test_java_interface_configuration_and_pinned_reader(monkeypatch):
    path = "module/src/main/java/org/demo/X.java"
    source = '''package org.demo;
import org.demo.Service;
import org.demo.Unused;
class X {
    @Value("${feature.mode}") private String mode;
    private Service client;
    private String unrelated() { return "other"; }
    String run() {
        return client.process(mode);
    }
}'''
    files = {
        "module/src/main/java/org/demo/Service.java": (
            "interface Service {\n String process(String m);\n void unrelated();\n}"),
        "module/src/main/resources/application.properties": "feature.mode=test\nother=private",
    }
    load = Mock(side_effect=lambda owner, repo, path, sha, token: files[path])
    monkeypatch.setattr(routes, "load_source", load)
    reader = routes._related_reader("owner", "project", "a"*40, "fixture")
    ctx = pipeline.build_context(source, path, verification.FindingRef(start_line=9), read_related=reader)
    assert ctx.related_files == 2 and ctx.tier == "cross_file"
    assert "String process(String m)" in ctx.snippet and "feature.mode=test" in ctx.snippet
    assert "Unused" not in ctx.snippet and "unrelated" not in ctx.snippet
    assert "other=private" not in ctx.snippet
    assert {call.args for call in load.call_args_list} == {
        ("owner", "project", p, "a"*40, "fixture") for p in files
    }


@pytest.mark.parametrize("path,source,related,helper", [
    ("src/app.py", "from .tools import helper\nfrom .skip import unused\ndef run():\n    return helper()",
     "src/tools.py", 'def helper():\n    password = "fixture-private-value"\n    return True\ndef unrelated(): pass'),
    ("src/app.ts", 'import { helper as choose } from "./tools";\nimport { unused } from "./skip";\n'
                   'function run() {\n  return choose();\n}',
     "src/tools.ts", 'export function helper() {\n const password = "fixture-private-value";\n return true;\n}\n'
                     'export function unrelated() {}'),
])
def test_cross_file_provider_boundary(monkeypatch, caplog, path, source, related, helper):
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    read = Mock(return_value=helper)
    provider = Mock(return_value="bad")
    with telemetry.request_report():
        pipeline.run_fix_pipeline(full_code=source, file_path=path, finding={"start_line": 4},
                                  generate=provider, models=["fixture"], read_related=read, max_repairs=1)
    read.assert_called_once_with(related)
    assert provider.call_count == 2
    for call in provider.call_args_list:
        prompt = call.args[1][-1]["content"]
        assert "Read-only reference " + related in prompt and "__REVAMP_SECRET_" in prompt
        assert all(word not in prompt for word in ["unused", "unrelated", "fixture-private-value"])
    assert "fixture-private-value" not in caplog.text and related not in caplog.text
    report = json.loads(next(r.args[0] for r in caplog.records if r.name == telemetry.__name__))
    for attempt in report["attempts"]:
        summary = attempt["context"]
        assert summary["related_files"] == 1 and summary["mode"] == "structural"
        assert summary["input_tokens_estimate"] <= budget.LIMITS["cross_file"]


def test_missing_or_forbidden_optional_source_is_omitted(monkeypatch):
    load = Mock(side_effect=HTTPException(403, "private"))
    monkeypatch.setattr(routes, "load_source", load)
    reader = routes._related_reader("o", "p", "a"*40, "fixture")
    ctx = pipeline.build_context("from .x import helper\ndef f():\n    return helper()", "src/main.py",
                                 verification.FindingRef(start_line=3), read_related=reader)
    load.assert_called_once()
    assert not ctx.related_files and "private" not in ctx.snippet


def test_traversal_and_unsupported_files_never_request_dependencies():
    reader = Mock()
    source = 'import {helper} from "../../private";\nfunction f() { return helper(); }'
    pipeline.build_context(source, "src/app.js", verification.FindingRef(start_line=2), read_related=reader)
    ctx = pipeline.build_context("line\n"*200, "file.rb", verification.FindingRef(start_line=99), read_related=reader)
    assert ctx.mode == "fallback" and len(ctx.snippet.splitlines()) <= 81
    reader.assert_not_called()


def test_oversize_method_keeps_marker_and_signature():
    text = "def run():\n" + "    value = 1\n"*1600 + "    return value"
    ctx = pipeline.build_context(text, "file.py", verification.FindingRef(start_line=900))
    assert ctx.truncated and "def run():" in ctx.snippet
    assert ">>   900 |     value = 1" in ctx.snippet
    assert budget.estimate(ctx.snippet) <= budget.LIMITS[ctx.tier]


def test_oversize_finding_abstains():
    provider = Mock()
    result = pipeline.run_fix_pipeline(full_code="x = '" + "a"*40000 + "'", file_path="file.py",
                                       finding={"start_line": 1}, models=["fixture"], generate=provider)
    assert result.status == "no_fix"
    provider.assert_not_called()


def test_java_distant_local_helper_and_same_package_interface():
    source = ("package demo;\nimport java.time.Clock;\nimport java.util.List;\nclass X {\n"
              "    private Service service;\n    private Clock clock;\n"
              "    private String helper() { return clock.toString(); }\n" + PAD +
              "    String skip() {return null;}\n    String run() {\n"
              "        return service.render(helper());\n    }\n}")
    number = source.splitlines().index("        return service.render(helper());") + 1
    reader = Mock(return_value="interface Service {\n String render(String value);\n String unused();\n}")
    ctx = pipeline.build_context(source, "src/demo/X.java", verification.FindingRef(start_line=number),
                                 read_related=reader)
    reader.assert_called_once_with("src/demo/Service.java")
    for expected in ("import java.time.Clock", "private Clock clock", "private String helper",
                     "String render(String value)", "private Service service"):
        assert expected in ctx.snippet
    assert "skip()" not in ctx.snippet and "unused()" not in ctx.snippet and "java.util" not in ctx.snippet


def test_related_reads_are_bounded_and_legacy_never_fetches(monkeypatch):
    source = ("from .a import one\nfrom .b import two\nfrom .c import three\n"
              "def f():\n    return one() + two() + three()")
    reader = Mock(return_value=None)
    ref = verification.FindingRef(start_line=5)
    pipeline.build_context(source, "src/x.py", ref, read_related=reader)
    assert reader.call_count == 2
    monkeypatch.setenv("AI_FIX_CONTEXT_PYTHON", "legacy")
    reader.reset_mock()
    assert pipeline.build_context(source, "src/x.py", ref, read_related=reader).mode == "legacy"
    reader.assert_not_called()


def test_no_generation_if_metadata_alone_exceeds_limit():
    generate = Mock()
    result = pipeline.run_fix_pipeline(full_code="x = 1", file_path="file.py",
                                       finding={"start_line": 1}, finding_message="x" * 12000,
                                       models=["fixture"], generate=generate)
    assert result.status == "no_fix"
    generate.assert_not_called()


def test_partial_read_cannot_spend_generation_reserve(monkeypatch):
    from backend.AI_fix import deadline

    reader = Mock()
    monkeypatch.setattr(deadline, "TOTAL", 108)
    with deadline.interactive():
        result = pipeline.build_context("from .x import helper\ndef run():\n    return helper()",
                                        "app.py", verification.FindingRef(start_line=3), read_related=reader)
    assert result.mode == "structural" and "return helper()" in result.snippet
    reader.assert_not_called()


def test_context_truncation_report_has_no_source(monkeypatch, caplog):
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    text = "def run():\n" + "    sample_private_name = 0\n"*1500
    with telemetry.request_report():
        pipeline.run_fix_pipeline(full_code=text, file_path="app.py", finding={"start_line": 1000},
                                  models=["fixture"], generate=lambda *_: "bad", max_repairs=0)
    report = json.loads(next(r.args[0] for r in caplog.records if r.name == telemetry.__name__))
    summary = report["attempts"][0]["context"]
    assert summary["truncated"] and summary["input_tokens_estimate"] <= budget.LIMITS[summary["tier"]]
    assert "sample_private_name" not in caplog.text


def test_unreferenced_private_declaration_is_excluded():
    source = 'password = "unrelated-credential"\nenabled = False\n'
    ctx = pipeline.build_context(source, "app.py", verification.FindingRef(start_line=2))
    assert "password" not in ctx.snippet and "unrelated-credential" not in ctx.snippet
    assert "enabled = False" in ctx.snippet



def test_web_budget_allows_related_context():
    from backend.AI_fix import deadline

    reader = Mock(return_value="def helper():\n    return 1\n")
    with deadline.interactive(web=True):
        result = pipeline.build_context("from .x import helper\ndef run():\n    return helper()",
                                        "app.py", verification.FindingRef(start_line=3), read_related=reader)
    assert "def helper():" in result.snippet
    reader.assert_called_once()
