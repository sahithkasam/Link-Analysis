import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import respx

from app.config import Settings
from app.errors import AnalysisError
from app.services.competitor_service import CompetitorService
from app.services.llm_service import LLMService
from tests.factories import sample_output


async def test_groq_schema_and_usage():
    route = respx.post("https://api.groq.com/openai/v1/chat/completions").respond(
        200,
        json={
            "choices": [{"message": {"content": sample_output().model_dump_json()}}],
            "usage": {"prompt_tokens": 123, "completion_tokens": 456},
        },
    )
    async with httpx.AsyncClient(trust_env=False) as client:
        result = await LLMService(
            client, Settings(_env_file=None, groq_api_key="test-value")
        ).complete("groq", "openai/gpt-oss-120b", "evidence")
    payload = json.loads(route.calls[0].request.content)
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert payload["model"] == "openai/gpt-oss-120b"
    schema = payload["response_format"]["json_schema"]["schema"]
    assert "maxLength" not in schema["$defs"]["SEOProposal"]["properties"]["recommended_title"]
    assert "minItems" not in schema["$defs"]["AnalysisProposal"]["properties"]["top_services"]
    assert result.input_tokens == 123
    assert result.output_tokens == 456


async def test_groq_model_fallback():
    def response(request):
        model = json.loads(request.content)["model"]
        if model == "openai/gpt-oss-120b":
            return httpx.Response(429)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": sample_output().model_dump_json()}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
            },
        )

    route = respx.post("https://api.groq.com/openai/v1/chat/completions").mock(side_effect=response)
    async with httpx.AsyncClient(trust_env=False) as client:
        settings = Settings(
            _env_file=None,
            groq_api_key="test-value",
            llm_provider="groq",
            llm_model="openai/gpt-oss-120b",
            llm_fallback_provider="groq",
            llm_fallback_model="openai/gpt-oss-20b",
        )
        result = await LLMService(client, settings).analyze("evidence", [])
    assert result.model == "openai/gpt-oss-20b"
    assert route.call_count == 2


async def test_groq_native_validation_retry():
    route = respx.post("https://api.groq.com/openai/v1/chat/completions")
    route.side_effect = [
        httpx.Response(400, json={"error": {"code": "json_validate_failed"}}),
        httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": sample_output().model_dump_json()}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 20},
            },
        ),
    ]
    async with httpx.AsyncClient(trust_env=False) as client:
        result = await LLMService(
            client,
            Settings(
                _env_file=None,
                groq_api_key="test-value",
                llm_provider="groq",
                llm_model="openai/gpt-oss-120b",
            ),
        ).analyze("evidence", [])
    assert result.attempts == 2
    assert route.call_count == 2
    second = json.loads(route.calls[1].request.content)
    assert "Provider validation rejected" in second["messages"][1]["content"]


@pytest.mark.parametrize("provider", ["gemini", "anthropic"])
async def test_provider_payloads(provider):
    body = sample_output().model_dump_json()
    if provider == "gemini":
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent"
        )
        response = {
            "candidates": [{"content": {"parts": [{"text": body}]}}],
            "usageMetadata": {"promptTokenCount": 123, "candidatesTokenCount": 456},
        }
    else:
        endpoint = "https://api.anthropic.com/v1/messages"
        response = {
            "content": [{"type": "text", "text": body}],
            "usage": {"input_tokens": 123, "output_tokens": 456},
        }
    route = respx.post(endpoint).respond(200, json=response)
    async with httpx.AsyncClient(trust_env=False) as client:
        service = LLMService(
            client, Settings(_env_file=None, **{f"{provider}_api_key": "test-value"})
        )
        result = await service.complete(provider, "test-model", "site content")
    assert result.input_tokens == 123
    assert result.output_tokens == 456
    assert result.text == body
    request_body = json.loads(route.calls[0].request.content)
    if provider == "gemini":
        assert "responseJsonSchema" in request_body["generationConfig"]
    else:
        assert request_body["output_config"]["format"]["type"] == "json_schema"


async def test_openai_sdk(monkeypatch):
    create = AsyncMock(
        return_value=SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=sample_output().model_dump_json()))
            ],
            usage=SimpleNamespace(prompt_tokens=123, completion_tokens=456),
        )
    )
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=sdk)
    context.__aexit__ = AsyncMock(return_value=None)
    monkeypatch.setattr("app.services.llm_service.AsyncOpenAI", MagicMock(return_value=context))
    async with httpx.AsyncClient(trust_env=False) as client:
        result = await LLMService(
            client, Settings(_env_file=None, openai_api_key="test-value")
        ).complete("openai", "gpt-4.1-mini", "evidence")
    assert result.input_tokens == 123
    assert create.call_args.kwargs["response_format"]["json_schema"]["strict"] is True


@pytest.mark.parametrize(
    "status,message", [(401, "authentication"), (429, "rate limit"), (500, "provider unavailable")]
)
async def test_provider_failure_fallback(status, message):
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/test:generateContent"
    ).respond(status)
    async with httpx.AsyncClient(trust_env=False) as client:
        service = LLMService(
            client,
            Settings(
                _env_file=None,
                llm_provider="gemini",
                llm_model="test",
                gemini_api_key="test-value",
                llm_fallback_provider="openai",
            ),
        )
        with pytest.raises(AnalysisError) as exc:
            await service.analyze("site", [])
    assert exc.value.code == "LLM_ERROR"
    assert message in exc.value.message
    assert "test-value" not in exc.value.message


async def test_search_optional_and_real_results():
    async with httpx.AsyncClient(trust_env=False) as client:
        assert (
            await CompetitorService(client, Settings(_env_file=None)).search("Acme", "Retail") == []
        )
        route = respx.post("https://api.tavily.com/search").respond(
            200,
            json={
                "results": [
                    {"title": "Other", "url": "https://other.example", "content": "Retail reports"}
                ]
            },
        )
        results = await CompetitorService(
            client, Settings(_env_file=None, search_api_key="test-value")
        ).search("Acme", "Retail")
        assert results[0]["url"] == "https://other.example"
        assert route.called
