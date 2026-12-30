"""Offline compatibility and paired prompt trials for versioned repair guidance."""
import json
import logging
from unittest.mock import Mock

import pytest

from backend.AI_fix import pipeline, routes, rulebook, telemetry, verification
from backend.AI_fix.knowledge import project, registry

PATH = "service/src/main/java/app/Sample.java"
SOURCE = """package app;
import org.springframework.stereotype.Service;
@Service
class Sample {
    boolean run() {
        return false;
    }
}"""
POM = """<project xmlns="http://maven.apache.org/POM/4.0.0">
<parent><groupId>org.springframework.boot</groupId>
<artifactId>spring-boot-starter-parent</artifactId><version>3.3.2</version></parent>
<properties><java.version>17</java.version><note>private-build-data</note></properties>
</project>"""
META = {"language": "Java", "framework": "Spring Boot", "framework_version": "3.3.2", "java_version": 17}
TOPICS = [
    ("CWE-22", "files", "MultipartFile"), ("CWE-89", "queries", "JdbcTemplate"),
    ("CWE-502", "deserialization", "HttpMessageConverter"),
    ("CWE-20", "validation", "jakarta.validation"), ("CWE-798", "secrets", "getRequiredProperty"),
    ("CWE-79", "output", "HtmlUtils"),
]


PAIRS = {
    "files": ("readFile(name)", "readWithinRoot(name)"),
    "queries": ("findAccount(name)", "findBoundAccount(name)"),
    "deserialization": ("decode(data)", "decodeKnownDto(data)"),
    "validation": ("store(input)", "storeValidated(input)"),
    "secrets": ("localSecret()", "configuredSecret()"),
    "output": ("render(text)", "renderEscapedText(text)"),
}


def trial(cwe, metadata, read=None, pair=("false", "true")):
    code, template = rulebook.lookup("fixture", [cwe])
    finding = dict(scanner="CustomRules", rule_id="fixture", file_path=PATH, start_line=6,
                   end_line=6, guidance_metadata=metadata)
    edit = {"search": f"return {pair[0]};", "replace": f"return {pair[1]};"}
    source = SOURCE.replace("return false;", edit["search"])
    model = Mock(return_value=json.dumps({"edits": [edit]}))
    result = pipeline.run_fix_pipeline(full_code=source, file_path=PATH, finding=finding,
                                       cwe=code, fix_template=template, read_related=read,
                                       generate=model, models=["fixture"], max_repairs=0)
    model.assert_called_once()
    return result, model.call_args.args[1][-1]["content"]


@pytest.fixture(autouse=True)
def local_rule(monkeypatch):
    monkeypatch.setenv("AI_FIX_FRAMEWORK_GUIDANCE", "1")
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "fixture", "languages": ["java"], "pattern": "return false;"},
    ])


@pytest.mark.parametrize("cwe,topic,api", TOPICS)
def test_paired_generic_and_specialized(cwe, topic, api, monkeypatch):
    import re
    pair = PAIRS[topic]
    monkeypatch.setattr(verification, "_CUSTOM_RULES", [
        {"id": "fixture", "languages": ["java"], "pattern": re.escape(pair[0])},
    ])
    reader = Mock()
    monkeypatch.setenv("AI_FIX_FRAMEWORK_GUIDANCE", "0")
    old, baseline = trial(cwe, META, reader, pair)
    monkeypatch.setenv("AI_FIX_FRAMEWORK_GUIDANCE", "1")
    new, guided = trial(cwe, META, reader, pair)
    reader.assert_not_called()
    assert rulebook.CWE_FIX_TEMPLATES[cwe] in baseline and api not in baseline
    assert f"[java.boot3.{topic} v1]" in guided and api in guided
    assert "Require human review" in guided and "Do not claim these tests ran" in guided
    assert old.status == new.status == "verified" and old.diff == new.diff
    assert old.checks == new.checks and new.fixed_code == f"return {pair[1]};"


@pytest.mark.parametrize("framework,version,jdk,namespace", [
    ("Spring Framework", "5.3.31", "1.8", "javax"), ("spring-boot", "2.7.18", 11, "javax"),
    ("spring", "6.2.2", 17, "jakarta"), ("SpringBoot", "3.5.1", 21, "jakarta"),
])
def test_compatible_validation_namespaces(framework, version, jdk, namespace):
    record = registry.select("CWE-20", "JAVA", framework, version, jdk)
    assert namespace + ".validation" in record.render()
    assert ("javax" if namespace == "jakarta" else "jakarta") not in record.render()


@pytest.mark.parametrize("framework,version,jdk", [
    ("spring", "7.0.0", 17), ("spring-boot", "6.2", 17), ("spring", "3.3", 17),
    ("spring-boot", "3.2", 11), ("spring", "6.1-SNAPSHOT", 17),
    ("spring", "", 17), ("spring", "6.2.invalid", 17), ("unrelated", "3.3", 17),
    ("java", "17", 11), ("java", "1.7", 7),
])
def test_incompatible_versions_preserve_generic(framework, version, jdk):
    args = dict(language="java", framework=framework, version=version, java_version=jdk)
    assert rulebook.lookup("sql", **args) == rulebook.lookup("sql")
    assert registry.select("CWE-89", **args) is None


def test_explicit_cwe_overrides_rule_name_and_preserves_unrelated_templates():
    assert rulebook.lookup("sql", ["CWE-79: output encoding"])[0] == "CWE-79"
    assert rulebook.lookup("sql", ["CWE-9999"])[0] == "CWE-9999"
    assert rulebook.lookup("sql", ["89"])[0] == "CWE-89"
    assert rulebook.lookup("xss", "CWE-22")[0] == "CWE-22"
    for code, text in rulebook.CWE_FIX_TEMPLATES.items():
        assert rulebook.lookup("anything", [code], language="python", framework="spring",
                               version="6.2") == (code, text)


def test_standalone_java_has_distinct_apis():
    record = registry.select("CWE-89", "java", "java", "17")
    assert "PreparedStatement" in record.render() and "JdbcTemplate" not in record.render()
    assert len(registry.RECORDS) == len({r.key for r in registry.RECORDS}) == 30


def test_missing_metadata_uses_only_pinned_module_pom(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    loader = Mock(return_value=POM)
    monkeypatch.setattr(routes, "load_source", loader)
    read = routes._related_reader("owner", "repo", "a"*40, "fixture-token")
    with telemetry.request_report():
        _, prompt = trial("CWE-89", None, read)
    loader.assert_called_once_with("owner", "repo", "service/pom.xml", "a"*40, "fixture-token")
    assert "JdbcTemplate" in prompt and "private-build-data" not in prompt
    assert "private-build-data" not in caplog.text and "fixture-token" not in caplog.text
    report = json.loads(next(r.args[0] for r in caplog.records if r.name == telemetry.__name__))
    assert report["guidance"] == {"key": "java.boot3.queries", "version": 1}


@pytest.mark.parametrize("pom", [None, "<project>", "<!DOCTYPE project><project/>",
                                 POM.replace("3.3.2", "9.0.1"), POM.replace("3.3.2", "unknown")])
def test_unavailable_or_unsupported_build_uses_generic(pom):
    result, prompt = trial("CWE-89", None, Mock(return_value=pom))
    assert result.status == "verified"
    assert rulebook.CWE_FIX_TEMPLATES["CWE-89"] in prompt and "JdbcTemplate" not in prompt


def test_metadata_cannot_inject_template_or_force_new_read():
    reader = Mock(return_value=POM)
    _, prompt = trial("CWE-89", dict(META, framework_version="private-build-data"), reader)
    reader.assert_not_called()
    assert "private-build-data" not in prompt and "JdbcTemplate" not in prompt
    assert project.module_pom("../src/main/java/Test.java") is None


def test_conflicting_module_versions_abstain():
    conflicting = POM.replace("</properties>", "<maven.compiler.release>11</maven.compiler.release></properties>")
    assert project.parse_pom(conflicting) == {}
    assert project.profile({"java_version": 11}, SOURCE, PATH, lambda path: POM) == {}
    assert registry.select("CWE-20", "java", "spring-boot", "3.0.0", 21) is None


def test_optional_guidance_yields_to_source_budget(monkeypatch):
    from backend.AI_fix.context import budget

    monkeypatch.setitem(budget.LIMITS, "method", 700)
    result, prompt = trial("CWE-89", META)
    assert result.status == "verified"
    assert "return false;" in prompt and "JdbcTemplate" not in prompt
    assert rulebook.CWE_FIX_TEMPLATES["CWE-89"] in prompt


def test_module_version_from_maven_property():
    pom = POM.replace("3.3.2", "$" + "{boot.release}").replace(
        "<properties>", "<properties><boot.release>3.3.2</boot.release>")
    assert project.parse_pom(pom)["framework_version"] == "3.3"
