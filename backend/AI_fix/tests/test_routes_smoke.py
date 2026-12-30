import base64
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from backend.AI_fix import routes


def test_contract():
    contract = Path(__file__).parents[1] / "evaluation" / "contract.json"
    response = routes.AIFixResponse.model_json_schema()
    # The Phase 0 schema is immutable. Only these optional extensions are allowed.
    for key in ("fix_id", "verification_level", "verification_complete", "verification_evidence",
                "verification_reasons", "attempt_history", "orchestration"):
        assert key not in response.get("required", [])
        response["properties"].pop(key)
    assert json.loads(contract.read_text()) == {
        "request": routes.AIFixRequest.model_json_schema(),
        "response": response,
    }
    assert any(r.path == "/fix-vulnerability" and r.methods == {"POST"}
               and r.response_model is routes.AIFixResponse for r in routes.router.routes)


@pytest.mark.parametrize("path,status,data,expected", [
    ("../file", 200, {}, 400),
    ("file", 403, {}, 403),
    ("file", 404, {}, 404),
    ("file", 200, {"type": "dir"}, 415),
    ("file", 200, {"type": "file", "size": routes.MAX_FILE_BYTES + 1}, 413),
    ("file", 200, {"type": "file", "encoding": "base64", "content": "AA=="}, 415),
])
def test_source_errors(monkeypatch, path, status, data, expected):
    get = Mock(return_value=Mock(status_code=status, json=lambda: data))
    monkeypatch.setattr(routes.requests, "get", get)
    with pytest.raises(HTTPException) as error:
        routes.load_source("o", "r", path, "a" * 40, "token")
    assert error.value.status_code == expected
    if expected == 400:
        get.assert_not_called()


def test_commit_pinned_source(monkeypatch):
    data = {"type": "file", "encoding": "base64", "content": base64.b64encode(b"x\r\n").decode()}
    get = Mock(return_value=Mock(status_code=200, json=lambda: data))
    monkeypatch.setattr(routes.requests, "get", get)
    assert routes.load_source("o", "r", "file", "a" * 40, "token") == "x\r\n"
    assert get.call_args.kwargs["params"] == {"ref": "a" * 40}
