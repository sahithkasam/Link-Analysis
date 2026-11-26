from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.utils.text import sentences


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AnalysisRequest(StrictModel):
    url: str = Field(json_schema_extra={"examples": ["https://example.com"]})


class Brand(StrictModel):
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    summary: str = Field(min_length=1)

    @field_validator("summary")
    @classmethod
    def summary_sentence_count(cls, value: str) -> str:
        if not 2 <= len(sentences(value)) <= 3:
            raise ValueError("Brand summary must contain two or three sentences")
        return value


class Competitor(StrictModel):
    name: str
    website: str | None
    main_service: str = Field(min_length=1)
    target_market: str = Field(min_length=1)
    strengths: list[str]
    gaps: list[str]
    source: Literal["web_search", "ai_suggestion"]
    source_url: str | None
    confidence: Literal["low", "medium", "high"]

    @model_validator(mode="after")
    def check_source(self) -> "Competitor":
        if self.source == "web_search" and not self.source_url:
            raise ValueError("Web search competitors require a source URL")
        return self


class CompetitorAnalysis(StrictModel):
    brand_overview: str
    category: str
    main_products_services: list[str]
    competitors: list[Competitor] = Field(min_length=3)
    strengths: list[str]
    opportunities: list[str]
    verification_note: str


Platform = Literal["Google", "Facebook", "Instagram", "LinkedIn", "X"]
PLATFORMS: tuple[str, ...] = ("Google", "Facebook", "Instagram", "LinkedIn", "X")


class SearchQuery(StrictModel):
    query: str
    platforms: list[Platform] = Field(min_length=1, max_length=3)
    search_intent: Literal["informational", "commercial", "transactional", "navigational"]
    business_relevance: str
    target_audience: str

    @field_validator("platforms")
    @classmethod
    def unique_platforms(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class ContentIdeas(StrictModel):
    landing_pages: list[str]
    faqs: list[str]
    blog_topics: list[str]
    location_pages: list[str]


class SEOImprovements(StrictModel):
    primary_keywords: list[str]
    secondary_keywords: list[str]
    long_tail_keywords: list[str]
    recommended_title: str = Field(min_length=1, max_length=60)
    meta_description: str = Field(min_length=1, max_length=160)
    content_ideas: ContentIdeas


class Service(StrictModel):
    name: str
    description: str
    target_industry: str
    target_customer: str
    main_benefit: str
    source: Literal["site_content", "inferred"]


class TargetAudience(StrictModel):
    primary_audience: list[str]
    secondary_audience: list[str]
    industry_segments: list[str]
    business_types: list[str]
    customer_profiles: list[str]
    geographic_focus: list[str] | None
    needs_challenges: list[str]
    interests: list[str]
    recommended_marketing_segments: list[str]


class Analysis(StrictModel):
    competitor_analysis: CompetitorAnalysis
    top_search_queries: list[SearchQuery] = Field(min_length=5, max_length=5)
    search_volume_note: str
    seo_improvements: SEOImprovements
    top_services: list[Service] = Field(min_length=5, max_length=5)
    target_audience: TargetAudience

    @model_validator(mode="after")
    def all_platforms_covered(self) -> "Analysis":
        covered = {platform for item in self.top_search_queries for platform in item.platforms}
        missing = [platform for platform in PLATFORMS if platform not in covered]
        if missing:
            raise ValueError(
                "top_search_queries must together cover every platform; missing: "
                + ", ".join(missing)
            )
        return self


class LLMOutput(StrictModel):
    brand: Brand
    analysis: Analysis


class SEOProposal(SEOImprovements):
    """Model-written prose, before deterministic SEO display-length formatting."""

    recommended_title: str = Field(min_length=1)
    meta_description: str = Field(min_length=1)


class AnalysisProposal(Analysis):
    seo_improvements: SEOProposal


class BrandProposal(StrictModel):
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    summary: str = Field(min_length=1)


class LLMProposal(StrictModel):
    brand: BrandProposal
    analysis: AnalysisProposal


class Meta(StrictModel):
    model: str
    provider: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cached: bool
    pages_analyzed: list[str]


class AnalysisResponse(LLMOutput):
    success: Literal[True] = True
    website: str
    meta: Meta


class ErrorDetail(StrictModel):
    code: str
    message: str


class ErrorResponse(StrictModel):
    success: Literal[False] = False
    website: str | None = None
    error: ErrorDetail
