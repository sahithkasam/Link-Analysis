import json

import pytest
from pydantic import ValidationError

from app.schemas import LLMOutput
from app.services.llm_service import validate_completion
from app.utils.text import fit_seo_text
from tests.factories import sample_output


def test_formats_overlong_seo_without_loosening_final_schema():
    data = sample_output().model_dump()
    seo = data["analysis"]["seo_improvements"]
    seo["recommended_title"] = (
        "Acme Retail Inventory Reporting and Sales Analytics for Growing Retail Businesses"
    )
    seo["meta_description"] = (
        "Acme helps retail teams track inventory and understand daily sales. "
        "Export detailed reports, monitor customer retention, collaborate with colleagues, "
        "and identify stock shortages across all of your stores."
    )
    with pytest.raises(ValidationError):
        LLMOutput.model_validate(data)
    result, changes = validate_completion(json.dumps(data))
    formatted = result.analysis.seo_improvements
    assert len(formatted.recommended_title) <= 60
    assert formatted.recommended_title.startswith("Acme")
    assert formatted.meta_description == (
        "Acme helps retail teams track inventory and understand daily sales."
    )
    assert changes == ["recommended_title", "meta_description"]
    assert result.analysis.top_services == sample_output().analysis.top_services


def test_structural_errors_are_never_patched_with_invented_content():
    data = sample_output().model_dump()
    data["analysis"]["top_services"].pop()
    with pytest.raises(ValidationError):
        validate_completion(json.dumps(data))


@pytest.mark.parametrize(
    "value,limit",
    [
        ("短い説明です。" * 30, 60),
        ("word " * 100, 160),
        ("x" * 1000, 60),
        ("Small title", 60),
    ],
)
def test_unicode_and_long_words_stay_bounded(value, limit):
    result = fit_seo_text(value, limit)
    assert 0 < len(result) <= limit


def test_already_valid_output_is_unchanged():
    original = sample_output()
    result, changes = validate_completion(original.model_dump_json())
    assert changes == []
    assert result == original


def test_summary_reuses_grounded_overview_instead_of_filler():
    data = sample_output().model_dump()
    data["brand"]["summary"] = "It provides inventory and sales dashboards."
    data["analysis"]["competitor_analysis"]["brand_overview"] = "Acme offers retail reporting."
    output, changes = validate_completion(json.dumps(data))
    assert output.brand.summary == sample_output().brand.summary
    assert changes == ["brand.summary"]
