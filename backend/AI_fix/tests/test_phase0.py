import json
import logging
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.AI_fix import pipeline, routes, telemetry, verification
from backend.AI_fix.ratelimit import CallLimiter

DATA = Path(__file__).parents[1] / "evaluation"
CASES = json.loads((DATA / "regression.json").read_text())


def test_fixture_distribution():
    assert Counter(c["file"].split(".")[-1] for c in CASES) == {
        "java": 30, "py": 20, "js": 15, "ts": 15, "go": 5, "rb": 5,
    }
    assert len({c["id"] for c in CASES}) == 90
    held = json.loads((DATA / "heldout.json").read_text())
    assert held and not {c["source"] for c in held}.intersection(c["source"] for c in CASES)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_regression(case, monkeypatch):
    expected = case["expected"]
    if expected == "404":
        monkeypatch.setattr(routes.requests, "get", Mock(return_value=Mock(status_code=404)))
        with pytest.raises(HTTPException) as error:
            routes.load_source("o", "r", case["file"], "a" * 40, "token")
        assert error.value.status_code == 404
    elif expected == "no_fix":
        result = pipeline.run_fix_pipeline(
            full_code=case["source"], file_path=case["file"], models=["fake"], max_repairs=0,
            finding={"rule_id": "stale", "start_line": 1, "end_line": 1},
            generate=lambda *_: json.dumps({"edits": case["edits"]}),
        )
        assert result.status == "no_fix" and not result.diff
    else:
        patched, error = verification.apply_edits(case["source"], case["edits"])
        if expected == "ambiguous":
            assert patched is None and "unique" in error
        else:
            assert patched == expected and error is None


@pytest.mark.parametrize("scenario", ["verified", "unavailable", "anonymous", "missing", "limited"])
def test_endpoint_equivalence(monkeypatch, caplog, scenario):
    from backend.database import config
    from backend.scanning_repos import routes as scanning

    monkeypatch.setattr("backend.AI_fix.verification._CUSTOM_RULES", [
        {"id": "r", "languages": ["python"], "pattern": "greeting = .PRIVATE."},
    ])
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/ai")
    user = "anonymous" if scenario == "anonymous" else "00000000-0000-0000-0000-000000000001"
    monkeypatch.setattr(scanning, "get_user_id", AsyncMock(return_value=user))
    monkeypatch.setattr(config, "is_db_available", lambda: True)
    session = MagicMock()
    monkeypatch.setattr(config, "AsyncSessionLocal", session)
    finding = SimpleNamespace(scanner_name="CustomRules", rule_id="r", severity="high", message="PRIVATE",
                              vulnerability_type="test", file_path="secret.py", start_line=1,
                              end_line=1, cwe_ids=[], owasp_categories=[])
    rows = [(finding, "a" * 40, {"scanned_commit": "a" * 40})]
    session.return_value.__aenter__.return_value.execute = AsyncMock(return_value=Mock(all=lambda: rows))
    monkeypatch.setattr(routes, "get_rotation_manager", lambda: None)
    monkeypatch.setattr(routes, "_groq_fallback", lambda _: None)
    monkeypatch.delenv("AI_FIX_PROVIDER", raising=False)
    monkeypatch.setenv("AI_FIX_API_KEY", "PRIVATE-key")
    monkeypatch.setenv("AI_FIX_BASE_URL", "https://PRIVATE.invalid/v1")
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", "https://PRIVATE.invalid/v1")
    monkeypatch.setenv("FIX_MODELS", "PRIVATE-model")
    monkeypatch.setenv("AI_FIX_VERIFY_EXTERNAL_SCANNER", "0")
    monkeypatch.setenv("AI_FIX_MIN_CALL_INTERVAL_S", "0")
    monkeypatch.setattr(routes, "_limiter", CallLimiter(per_finding_max=0 if scenario == "limited" else 8))
    monkeypatch.setattr(routes.build, "snapshot", lambda *_: "fixture")
    monkeypatch.setattr(routes.evidence.isolation, "run", Mock(return_value=b"same-tests"))
    source = "greeting = 'PRIVATE'"
    edit = json.dumps({"edits": [{"search": source, "replace": "greeting = 'Hello!'"}]})
    loader = Mock(return_value=source + "\n")
    if scenario == "missing":
        loader.side_effect = HTTPException(404, "File unavailable at the scanned commit")
    monkeypatch.setattr(routes, "load_source", loader)
    payload = dict(scan_id="scan", repo_owner="owner", repo_name="repo", file_path="secret.py",
                   vulnerability=dict(scanner="test", rule_id="r", severity="high", message="PRIVATE",
                                      vulnerability_type="test", location=dict(
                                          file="secret.py", start_line=1, end_line=1)))
    caplog.set_level(logging.INFO, logger=telemetry.__name__)
    responses = []
    with TestClient(app) as client:
        for enabled in ("0", "1"):
            monkeypatch.setenv("AI_FIX_TELEMETRY", enabled)
            replies = [Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": "bad"}}]}),
                       Mock(status_code=200, json=lambda: {"choices": [{"message": {"content": edit}}]})]
            if scenario == "unavailable":
                replies = [Mock(status_code=503)]
            monkeypatch.setattr(routes.requests, "post", Mock(side_effect=replies))
            response = client.post("/api/ai/fix-vulnerability", json=payload)
            responses.append((response.status_code, response.json()))
    assert responses[0] == responses[1]
    reports = [r.args[0] for r in caplog.records if r.name == telemetry.__name__]
    assert len(reports) == 1 and "PRIVATE" not in reports[0] and "secret.py" not in reports[0]
    report = json.loads(reports[0])
    assert report["request_id"]
    assert report["http"] == response.status_code == {
        "verified": 200, "unavailable": 200, "anonymous": 401, "missing": 404, "limited": 429,
    }[scenario]
    if scenario == "verified":
        assert response.json()["status"] == "verified"
        assert response.json()["checks"]["project_tests"] == "pass"
        assert set(report["ms"]) >= {"authentication", "authorization", "database", "source", "context"}
        first, second = report["attempts"]
        assert first["failure"] == "parse" and second["failure"] is None
        assert second["number"] == 2 and second["calls"][0]["http"] == 200
        assert set(second["ms"]) >= {"model", "generation", "provider_wait", "parse", "apply", "syntax", "security"}
    elif scenario == "unavailable":
        assert response.json()["status"] == "no_fix"
        assert report["attempts"][0]["failure"] == "unavailable"
    else:
        assert report["attempts"] == [] and "detail" in response.json()


def test_parallel_reports_keep_retry_calls_separate(monkeypatch, caplog):
    import asyncio
    monkeypatch.setenv("AI_FIX_BASE_URL", pipeline.GROQ_BASE_URL)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS", pipeline.GROQ_BASE_URL)

    monkeypatch.setenv("AI_FIX_TELEMETRY", "1")
    monkeypatch.setattr(pipeline, "_pace_provider_calls", lambda: None)
    caplog.set_level(logging.INFO, logger=telemetry.__name__)

    async def run(model):
        with telemetry.request_report():
            session = Mock()
            session.post.side_effect = [
                Mock(status_code=413),
                Mock(status_code=503),
            ]
            primary = pipeline.make_openai_compatible_generator(
                single_api_key="PRIVATE", session=session, fallback_model="smaller",
            )
            result = await asyncio.to_thread(
                pipeline.run_fix_pipeline,
                full_code="x = 1", file_path="sample.py", models=[model], max_repairs=0,
                finding={"rule_id": "r", "start_line": 1, "end_line": 1},
                generate=primary, fallback_provider=("backup", lambda *_: "bad"),
            )
            telemetry.finish(result.status)

    async def both():
        await asyncio.gather(run("first"), run("second"))

    asyncio.run(both())
    reports = [json.loads(r.args[0]) for r in caplog.records if r.name == telemetry.__name__]
    assert len({r["request_id"] for r in reports}) == 2
    assert {r["attempts"][0]["model"] for r in reports} == {
        telemetry.fingerprint("first"), telemetry.fingerprint("second"),
    }
    for report in reports:
        first, second = report["attempts"]
        assert [c["http"] for c in first["calls"]] == [413, 503]
        assert first["calls"][1]["model"] == telemetry.fingerprint("smaller")
        assert second["backup"] and second["failure"] == "parse"
