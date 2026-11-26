from unittest.mock import AsyncMock

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.main import app
from app.services.llm_service import Completion
from tests.factories import sample_output
from tests.test_extractor import HTML


@pytest.fixture
def client(monkeypatch):
    from app.config import Settings

    monkeypatch.setattr("app.main.Settings", lambda: Settings(_env_file=None))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_docs(client):
    for path in ("/docs", "/openapi.json", "/health"):
        assert client.get(path).status_code == 200
    schema = client.get("/openapi.json").json()
    assert schema["components"]["schemas"]["AnalysisRequest"]["properties"]["url"]["examples"] == [
        "https://example.com"
    ]


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"url": "not-a-url"}, 400, "INVALID_URL"),
        ({"url": "http://localhost"}, 400, "BLOCKED_URL"),
        ({"url": "http://169.254.169.254"}, 400, "BLOCKED_URL"),
        ({}, 422, "VALIDATION_ERROR"),
        ({"url": 42}, 422, "VALIDATION_ERROR"),
    ],
)
def test_bad_request(client, body, status, code):
    response = client.post("/link-analysis", json=body)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["success"] is False


@respx.mock
def test_success_cache(client):
    respx.get("https://example.com/").respond(200, text=HTML, headers={"content-type": "text/html"})
    respx.get("https://example.com/services").respond(403)
    mock = AsyncMock(return_value=Completion(sample_output().model_dump_json(), 100, 200))
    app.state.service.llm.complete = mock
    first = client.post("/link-analysis", json={"url": "example.com"})
    assert first.status_code == 200, first.text
    result = first.json()
    assert set(result) == {"success", "website", "brand", "analysis", "meta"}
    assert len(result["analysis"]["top_search_queries"]) == 5
    assert len(result["analysis"]["top_services"]) == 5
    assert result["meta"]["input_tokens"] == 100
    second = client.post("/link-analysis", json={"url": "example.com"})
    assert second.json()["meta"]["cached"] is True
    assert mock.await_count == 1


@respx.mock
def test_unreachable(client):
    respx.get("https://example.com/").mock(side_effect=httpx.ConnectError("secret must not leak"))
    response = client.post("/link-analysis", json={"url": "example.com"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "SITE_UNREACHABLE"
    assert "secret" not in response.text


def test_json_errors(client):
    assert client.get("/missing").json()["success"] is False
    assert (
        client.post(
            "/link-analysis", content="{", headers={"content-type": "application/json"}
        ).json()["error"]["code"]
        == "VALIDATION_ERROR"
    )
    app.state.service.analyze = AsyncMock(side_effect=RuntimeError("secret"))
    response = client.post("/link-analysis", json={"url": "example.com"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in response.text
