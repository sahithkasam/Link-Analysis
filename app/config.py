from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Defaults are the benchmarked, recommended configuration: only GROQ_API_KEY is needed.
    llm_provider: Literal["openai", "gemini", "anthropic", "groq"] = "groq"
    llm_model: str = "openai/gpt-oss-120b"
    llm_fallback_provider: Literal["openai", "gemini", "anthropic", "groq"] = "groq"
    llm_fallback_model: str = "openai/gpt-oss-20b"
    openai_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    search_api_key: SecretStr = SecretStr("")
    fetch_timeout: float = Field(default=10, gt=0)
    llm_timeout: float = Field(default=60, gt=0)
    max_download_bytes: int = Field(default=3_000_000, gt=0)
    # 2,500 keeps a full analysis inside Groq's free-tier 8,000 tokens/minute limit.
    content_token_budget: int = Field(default=2500, ge=256, le=32000)
    cache_ttl_seconds: int = Field(default=3600, ge=0)
    cache_max_entries: int = Field(default=128, ge=1)
    max_concurrent_analyses: int = Field(default=4, ge=1)

    def key(self, provider: str) -> str:
        return getattr(self, f"{provider}_api_key").get_secret_value()
