"""Phase 10.4 regression tests use synthetic Java only."""
import json
import shutil
import subprocess
from unittest.mock import Mock

import pytest

from backend.AI_fix import deadline, pipeline, semgrep_evidence as evidence, verification as v
from backend.AI_fix.evaluation.phase104 import CASES, fixture
from backend.AI_fix.repair import strategies


@pytest.mark.parametrize("name,required", [
    ("session", "credential"), ("sort", "never assign"), ("upload", "server-generated")])
def test_guidance(name, required):
    rule, source, _ = fixture(name)
    ref = v.FindingRef("Semgrep", rule, "Fixture.java", 3, 3)
    hint = strategies.java_flow_guidance("Fixture.java", ref, CASES[name][1],source)
    assert required in hint.lower()


def test_action_apply_only_for_complete_unique_edits():
    def parse(edits, **extra):
        data = {"action":"apply","edits":edits,**extra}
        return strategies.normalize(data, "first\nsecond\nfirst", "Fixture.java", None, "id")
    edit = dict(search="second",replace="corrected")
    assert parse([edit])[0] == [edit]
    for items in ([dict(edit,search="first")], [{"search":"second"}], [edit,"replace"], []):
        assert parse(items)[1]
    assert parse([edit],reason="defer")[1]
    assert parse([edit],source_fingerprint="stale")[1]


def test_cached_baseline_only(monkeypatch,tmp_path):
    binary = tmp_path / "semgrep"
    binary.write_text("fake")
    from backend.scanning_repos import semgrep_cli
    monkeypatch.setattr(semgrep_cli,"semgrep_executable",lambda:str(binary))
    monkeypatch.setattr(v,"_semgrep_available",lambda:True)
    config = ["a"]
    monkeypatch.setattr(v,"_single_rule_yaml",lambda *args:config[0])
    runs = []
    def scan(content, path, rule, cfg, *args, **kwargs):
        runs.append(content)
        return [{"line":1,"end_line":1,"column":1,"rule_id":rule}] if content.startswith("old") else []
    monkeypatch.setattr(evidence,"_execute",scan)
    ref = v.FindingRef("Semgrep","demo","Fixture.java",1,1)
    def check(source="old"):
        with deadline.interactive(web=True, background=True):
            return v.check_finding_removed("new","Fixture.java",ref,original=source,baseline={})
    assert check().ok and check().ok
    assert runs.count("old")==1 and runs.count("new")==2
    config[0]="b"
    assert check().ok and runs.count("old")==2
    assert check("old changed").ok and runs.count("old changed")==1
    binary.write_text("new version")
    assert check().ok and runs.count("old")==3
    assert not check("missing").ok and not check("missing").ok
    assert runs.count("missing")==2


@pytest.mark.parametrize("name", CASES)
def test_end_to_end_reference(monkeypatch,name):
    rule, source, reference = fixture(name)
    _,cwe,_,old,new = CASES[name]
    line = 4 if name=="session" else 3
    def scan(text, *args, **kwargs):
        return [] if text == reference else [{"line":line,"rule_id":rule}]
    monkeypatch.setattr(v,"semgrep_findings",scan)
    ask = Mock(return_value=json.dumps({"action":"apply","edits":[{"search":old,"replace":new}]}))
    with deadline.interactive(web=True,background=True):
        result = pipeline.run_fix_pipeline(full_code=source,file_path="Fixture.java",
            finding=v.FindingRef("Semgrep",rule,"Fixture.java",line,line),generate=ask,models=["control"],
            verify_external_scanner=True,enforce_contract=True,cwe=cwe,max_repairs=0)
    assert result.candidate == reference and result.checks["finding_removed"]=="pass"


def test_cache_expiry_and_retry(monkeypatch,tmp_path):
    from backend.scanning_repos import semgrep_cli
    binary = tmp_path / "semgrep"
    binary.touch()
    monkeypatch.setattr(semgrep_cli, "semgrep_executable", lambda: str(binary))
    scan = Mock(return_value=[dict(rule_id="r",line=1,end_line=1,column=1)])
    monkeypatch.setattr(evidence, "_execute", scan)
    with evidence.original_scan():
        args = ("original","Fixture.java","r","cfg")
        evidence.run_scan(*args)[0]["line"] = 42
        assert evidence.run_scan(*args)[0]["line"] == 1
        with evidence.retry_scan():
            evidence.run_scan(*args)
        assert scan.call_count == 2
        monkeypatch.setattr(evidence,"_TTL",-1)
        evidence.run_scan("another",*args[1:])
        evidence.run_scan("another",*args[1:])
        assert scan.call_count == 4


@pytest.mark.parametrize("position", [0, -1, True, "1", None])
def test_invalid_coordinates_cannot_be_reused(position):
    hit = dict(check_id="r", path="A.java", start=dict(line=position,col=1), end=dict(line=1))
    with pytest.raises(ValueError):
        evidence.parse_report(dict(errors=[],time=dict(rules=["r"]),paths=dict(scanned=["A.java"]),
                                   results=[hit]),"A.java","r")


def test_java_reference_behavior(tmp_path):
    if not shutil.which("javac") or not shutil.which("java"):
        pytest.skip("JDK required")
    # Compile only the hand-authored controls, never arbitrary provider output.
    methods = "\n".join(fixture(name)[2].split("{", 1)[1].rsplit("}", 1)[0] for name in CASES)
    source = """import java.io.*;
import java.security.Principal;
import java.nio.file.*;
class Fixture {
  @interface RequestParam {}
  interface MultipartFile { void transferTo(File target) throws IOException; }
  static class HttpServletRequest {
    String stored;
    HttpServletRequest getSession(){ return this; }
    void setAttribute(String key,String value){ if(!key.equals("user")) throw new AssertionError(); stored=value; }
  }
""" + methods + """
  public static void main(String[] args) throws Exception {
    Fixture f = new Fixture();
    HttpServletRequest request = new HttpServletRequest();
    f.save(request, () -> "trusted");
    assert request.stored.equals("trusted");
    for (String key : new String[]{"id","name"})
      assert f.list(key).equals("SELECT id, name FROM records ORDER BY " + key);
    try { f.list("unsupported"); throw new AssertionError(); } catch (IllegalArgumentException expected) {}
    File root = new File(".").getCanonicalFile();
    File first = f.store(file -> Files.writeString(file.toPath(), "first"), root);
    File second = f.store(file -> Files.writeString(file.toPath(), "second"), root);
    assert first.getParentFile().equals(root) && second.getParentFile().equals(root);
    assert !first.equals(second) && Files.readString(first.toPath()).equals("first");
    assert Files.readString(second.toPath()).equals("second");
  }
}"""
    (tmp_path/"Fixture.java").write_text(source,encoding="utf8")
    subprocess.run(["javac","-proc:none","Fixture.java"],cwd=tmp_path,timeout=30,check=True)
    subprocess.run(["java","-ea","-cp",".","Fixture"],cwd=tmp_path,timeout=30,check=True)
