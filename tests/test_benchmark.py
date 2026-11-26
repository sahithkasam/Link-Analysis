import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config import Settings
from app.services.llm_service import Completion
from app.services.website_extractor import Extraction
from scripts.benchmark_models import run
from tests.factories import sample_output


@pytest.mark.parametrize("format_first", [False, True])
async def test_benchmark_counts_rejected_generations(monkeypatch, project_tmp_path, format_first):
    tmp_path = project_tmp_path
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "scripts.benchmark_models.Settings",
        lambda: Settings(_env_file=None, groq_api_key="test-value"),
    )
    monkeypatch.setattr(
        "scripts.benchmark_models.WebsiteExtractor.extract",
        AsyncMock(return_value=Extraction([], "test site evidence")),
    )
    response = httpx.Response(
        400,
        request=httpx.Request("POST", "https://api.groq.com"),
        json={"error": {"code": "json_validate_failed"}},
    )
    completion = Completion(sample_output().model_dump_json(), 100, 200)
    first = sample_output().model_dump()
    if format_first:
        first["analysis"]["seo_improvements"]["recommended_title"] = "Acme retail reports " * 8
    first_completion = Completion(json.dumps(first), 100, 200)
    monkeypatch.setattr(
        "scripts.benchmark_models.LLMService.complete",
        AsyncMock(
            side_effect=[
                first_completion,
                httpx.HTTPStatusError("rejected", request=response.request, response=response),
                completion,
            ]
        ),
    )
    await run(["https://one.example", "https://two.example", "https://three.example"])
    data = json.loads((tmp_path / "samples/benchmark_results.json").read_text(encoding="utf-8"))
    measured = data["models"][0]
    assert measured["schema_validity_rate"] == 2 / 3
    assert measured["raw_schema_validity_rate"] == (1 / 3 if format_first else 2 / 3)
    assert measured["runs"][0]["normalizations"] == (["recommended_title"] if format_first else [])
    assert measured["runs"][1]["http_status"] == 400
    assert measured["runs"][1]["provider_error_code"] == "json_validate_failed"
    assert measured["mean_cost_usd"] == (100 * 0.15 + 200 * 0.60) / 1_000_000
    assert data["models"][1]["status"].startswith("not measured")
