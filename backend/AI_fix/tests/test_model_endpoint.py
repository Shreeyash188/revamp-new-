import asyncio

from main import app, list_models


def test_model_discovery_route_is_registered():
    assert any(route.path == "/v1/models" for route in app.routes)


def test_model_discovery_returns_openai_compatible_shape():
    payload = asyncio.run(list_models())

    assert payload["object"] == "list"
    assert isinstance(payload["data"], list)
    for model in payload["data"]:
        assert model["object"] == "model"
        assert model["id"]
        assert model["owned_by"] == "revamp"
