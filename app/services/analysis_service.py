import asyncio
import time
from collections import OrderedDict

import httpx

from app.config import Settings
from app.errors import AnalysisError
from app.schemas import AnalysisResponse, Meta
from app.services.competitor_service import CompetitorService
from app.services.llm_service import LLMService
from app.services.website_extractor import WebsiteExtractor
from app.utils.validators import normalize_url, validate_public_url


class AnalysisService:
    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self.settings = settings
        self.extractor = WebsiteExtractor(client, settings)
        self.llm = LLMService(client, settings)
        self.competitors = CompetitorService(client, settings)
        self.cache: OrderedDict[str, tuple[float, AnalysisResponse]] = OrderedDict()
        self.semaphore = asyncio.Semaphore(settings.max_concurrent_analyses)

    async def analyze(self, url: str) -> AnalysisResponse:
        url = normalize_url(url)
        await validate_public_url(url)
        async with self.semaphore:
            cached = self.cache.get(url)
            if cached and cached[0] > time.monotonic():
                result = cached[1].model_copy(deep=True)
                result.meta.cached = True
                result.meta.latency_ms = 0
                result.meta.input_tokens = result.meta.output_tokens = 0
                return result
            self.cache.pop(url, None)
            try:
                # Per-read HTTP timeouts cannot stop a slowly trickling site; cap the total.
                extraction = await asyncio.wait_for(
                    self.extractor.extract(url), self.settings.fetch_timeout * 3
                )
            except TimeoutError:
                raise AnalysisError(
                    "FETCH_TIMEOUT", "The website took too long to respond.", 504
                ) from None
            home = extraction.pages[0]
            evidence = await self.competitors.search(home["title"], home["meta_description"])
            generated = await self.llm.analyze(extraction.content, evidence)
            result = AnalysisResponse(
                **generated.output.model_dump(),
                website=url,
                meta=Meta(
                    model=generated.model,
                    provider=generated.provider,
                    latency_ms=generated.latency_ms,
                    input_tokens=generated.input_tokens,
                    output_tokens=generated.output_tokens,
                    cached=False,
                    pages_analyzed=[page["url"] for page in extraction.pages],
                ),
            )
            self.cache[url] = (
                time.monotonic() + self.settings.cache_ttl_seconds,
                result.model_copy(deep=True),
            )
            while len(self.cache) > self.settings.cache_max_entries:
                self.cache.popitem(last=False)
            return result
