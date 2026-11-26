"""Save real extraction evidence for quality review without using an LLM key."""

import asyncio
import json
from pathlib import Path

import httpx

from app.config import Settings
from app.errors import AnalysisError
from app.services.website_extractor import WebsiteExtractor


async def run() -> None:
    directory = Path("samples/extractions")
    await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
    settings = Settings()
    async with httpx.AsyncClient(
        timeout=settings.fetch_timeout,
        trust_env=False,
        headers={"User-Agent": "Mozilla/5.0 (compatible; LinkAnalysis/1.0)"},
    ) as client:
        extractor = WebsiteExtractor(client, settings)
        for name, url in [
            ("python", "https://www.python.org"),
            ("stripe", "https://stripe.com"),
            ("brooklinen", "https://www.brooklinen.com"),
            ("pimlico", "https://www.pimlicoplumbers.com"),
        ]:
            try:
                result = await extractor.extract(url)
                (directory / f"{name}.json").write_text(
                    json.dumps(
                        {"website": url, "pages": result.pages, "cleaned_content": result.content},
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                print(
                    f"{url}: {len(result.pages)} pages, {len(result.content)} characters\n"
                    f"{result.content[:1200]}\n"
                )
            except AnalysisError as exc:
                print(f"{url}: {exc.code}: {exc.message}")


if __name__ == "__main__":
    asyncio.run(run())
