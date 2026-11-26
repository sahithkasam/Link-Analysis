import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.errors import AnalysisError
from app.services.llm_service import Completion, LLMService, enforce_sources
from tests.factories import sample_output


@pytest.mark.parametrize("field", ["top_services", "top_search_queries"])
def test_exact_five(field):
    data = sample_output().model_dump()
    data["analysis"][field].pop()
    with pytest.raises(ValidationError):
        type(sample_output()).model_validate(data)


def test_queries_must_cover_all_platforms():
    data = sample_output().model_dump()
    for query in data["analysis"]["top_search_queries"]:
        query["platforms"] = ["Google"]
    with pytest.raises(ValidationError, match="missing: Facebook, Instagram, LinkedIn, X"):
        type(sample_output()).model_validate(data)


def test_query_platforms_deduplicated_and_multi_platform_allowed():
    data = sample_output().model_dump()
    queries = data["analysis"]["top_search_queries"]
    queries[0]["platforms"] = ["Google", "LinkedIn", "Google"]
    queries[3]["platforms"] = ["Google"]
    queries[4]["platforms"] = ["X", "Facebook"]
    # LinkedIn is still covered by query 0, so the output is valid.
    result = type(sample_output()).model_validate(data)
    assert result.analysis.top_search_queries[0].platforms == ["Google", "LinkedIn"]


def test_seo_limit():
    data = sample_output().model_dump()
    data["analysis"]["seo_improvements"]["recommended_title"] = "x" * 61
    with pytest.raises(ValidationError):
        type(sample_output()).model_validate(data)


@pytest.mark.parametrize("invalid_count", [0, 1, 2, 3])
async def test_retry_fallback(invalid_count):
    async with httpx.AsyncClient() as client:
        service = LLMService(
            client,
            Settings(
                _env_file=None,
                llm_provider="openai",
                llm_model="gpt-4.1-mini",
                llm_fallback_provider="gemini",
                llm_fallback_model="gemini-3.5-flash-lite",
            ),
        )
        valid = Completion(sample_output().model_dump_json(), 100, 200)
        service.complete = AsyncMock(
            side_effect=[Completion("broken", 10, 10)] * invalid_count + [valid]
        )
        if invalid_count == 3:
            with pytest.raises(AnalysisError) as exc:
                await service.analyze("evidence", [])
            assert exc.value.code == "LLM_OUTPUT_INVALID"
        else:
            result = await service.analyze("evidence", [])
            assert result.attempts == invalid_count + 1
            assert result.input_tokens == 100 + invalid_count * 10
            assert result.provider == ("gemini" if invalid_count == 2 else "openai")


async def test_llm_attempt_has_total_deadline():
    async def stalled(*args):
        await asyncio.sleep(5)

    async with httpx.AsyncClient() as client:
        service = LLMService(client, Settings(_env_file=None, llm_timeout=0.05))
        service.complete = stalled
        with pytest.raises(AnalysisError) as exc:
            await service.analyze("evidence", [])
    assert exc.value.code == "LLM_ERROR"
    assert "timeout" in exc.value.message


def test_forged_search_source():
    output = sample_output()
    competitor = output.analysis.competitor_analysis.competitors[0]
    competitor.source = "web_search"
    competitor.source_url = "https://invented.example"
    enforce_sources(output, [])
    assert competitor.source == "ai_suggestion"
    assert competitor.confidence == "low"
