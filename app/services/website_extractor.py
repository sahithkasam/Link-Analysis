import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.config import Settings
from app.errors import AnalysisError
from app.utils.text import clean, dedupe, trim_sections
from app.utils.validators import validate_public_url


@dataclass
class Extraction:
    pages: list[dict[str, Any]]
    content: str


def page_priority(url: str) -> tuple[int, int, int]:
    parsed = urlsplit(url)
    parts = parsed.path.strip("/").lower().split("/")
    tail = parts[-1]
    if tail in {"about", "about-us", "company", "our-story"}:
        rank = 0
    elif tail in {"services", "products", "solutions"}:
        rank = 1
    elif tail == "pricing":
        rank = 2
    elif tail in {"contact", "contact-us"}:
        rank = 3
    else:
        rank = 4
    return rank, len(parts), int(bool(parsed.query))


def parse_html(html: str, url: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    meta = {
        str(tag.get("name") or tag.get("property")): str(tag.get("content", ""))
        for tag in soup.select("meta[content]")
    }
    structured: list[Any] = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.get_text())
            nodes = data if isinstance(data, list) else [data]
            for node in nodes:
                if isinstance(node, dict):
                    structured.extend(node.get("@graph", [node]))
        except (ValueError, TypeError, RecursionError):
            continue
    structured = [
        item
        for item in structured
        if isinstance(item, dict)
        and any(
            kind in str(item.get("@type", ""))
            for kind in ("Organization", "LocalBusiness", "Product", "Service")
        )
    ]
    links = [
        (urljoin(url, str(a.get("href"))), clean(a.get_text(" "))) for a in soup.select("a[href]")
    ]
    canonical = soup.select_one('link[rel="canonical"]')
    result = {
        "url": url,
        "title": clean(soup.title.get_text()) if soup.title else "",
        "meta_description": meta.get("description", ""),
        "meta_keywords": meta.get("keywords", ""),
        "open_graph": {key: value for key, value in meta.items() if key.startswith("og:")},
        "canonical_url": urljoin(url, str(canonical.get("href"))) if canonical else None,
        "lang": soup.html.get("lang") if soup.html else None,
        "json_ld": structured,
        "headings": dedupe(h.get_text(" ") for h in soup.select("h1,h2,h3")),
        "nav": dedupe(a.get_text(" ") for a in soup.select('nav a, [role="navigation"] a')),
        "contact_signals": {
            "addresses": dedupe(a.get_text(" ") for a in soup.select("address")),
            "phones": dedupe(
                href.removeprefix("tel:") for href, _ in links if href.startswith("tel:")
            ),
            "social_profiles": dedupe(
                href
                for href, _ in links
                if urlsplit(href).hostname
                in {
                    "www.linkedin.com",
                    "linkedin.com",
                    "instagram.com",
                    "www.instagram.com",
                    "facebook.com",
                    "www.facebook.com",
                    "x.com",
                    "twitter.com",
                }
            ),
        },
        "links": links,
    }
    for tag in soup.select(
        'script,style,noscript,svg,iframe,form,header,footer,nav,[role="banner"],[role="contentinfo"],[id*="cookie"],[class*="cookie"],[id*="consent"]'
    ):
        tag.decompose()
    body = soup.select_one("main") or soup.body or soup
    result["body"] = dedupe(body.get_text("\n").splitlines())
    return result


class WebsiteExtractor:
    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self.client, self.settings = client, settings

    async def fetch(self, url: str, domain: str | None = None) -> dict[str, Any]:
        for hop in range(6):
            url = await validate_public_url(url)
            if domain and urlsplit(url).hostname != domain:
                raise AnalysisError("BLOCKED_URL", "Sub-pages must remain on the same domain.", 400)
            try:
                async with self.client.stream("GET", url, follow_redirects=False) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        if hop == 5 or not response.headers.get("location"):
                            raise AnalysisError(
                                "SITE_UNREACHABLE", "Too many or invalid redirects."
                            )
                        url = urljoin(url, response.headers["location"])
                        continue
                    if response.status_code in {401, 403, 429}:
                        raise AnalysisError(
                            "ACCESS_DENIED",
                            "The website denied access or rate limited this request.",
                        )
                    if response.status_code >= 400:
                        raise AnalysisError(
                            "SITE_UNREACHABLE",
                            "The website returned an unsuccessful status.",
                        )
                    content_type = (
                        response.headers.get("content-type", "").split(";")[0].strip().lower()
                    )
                    if content_type not in {"text/html", "application/xhtml+xml"}:
                        raise AnalysisError("NOT_HTML", "The URL must return HTML content.", 415)
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > self.settings.max_download_bytes:
                            raise AnalysisError(
                                "CONTENT_TOO_LARGE",
                                "The website exceeds the download size limit.",
                                413,
                            )
                    return await asyncio.to_thread(
                        parse_html,
                        content.decode(response.encoding or "utf-8", errors="replace"),
                        str(response.url),
                    )
            except httpx.TimeoutException:
                raise AnalysisError(
                    "FETCH_TIMEOUT", "The website took too long to respond.", 504
                ) from None
            except httpx.HTTPError:
                raise AnalysisError(
                    "SITE_UNREACHABLE", "Could not connect securely to the website."
                ) from None
        raise AnalysisError("SITE_UNREACHABLE", "Could not fetch the website.")

    async def extract(self, url: str) -> Extraction:
        home = await self.fetch(url)
        domain = urlsplit(home["url"]).hostname
        candidates = dedupe(
            href.split("#")[0]
            for href, text in home["links"]
            if urlsplit(href).hostname == domain
            and re.search(
                r"about|services|products|solutions|pricing|contact",
                href + " " + text,
                re.I,
            )
        )
        candidates = [link for link in candidates if link.rstrip("/") != home["url"].rstrip("/")]
        # Hub and about pages describe the business better than deeply nested
        # promotional/product links that happen to appear first in the menu.
        candidates.sort(key=page_priority)
        candidates = candidates[:3]
        results = await asyncio.gather(
            *(self.fetch(link, domain) for link in candidates), return_exceptions=True
        )
        pages = [home] + [result for result in results if isinstance(result, dict)]
        seen: set[str] = set()
        for page in pages:
            page["body"] = [
                line for line in page["body"] if line not in seen and not seen.add(line)
            ]
        if sum(len(" ".join(page["body"])) for page in pages) < 200:
            raise AnalysisError(
                "INSUFFICIENT_CONTENT",
                "Not enough readable content. Try a public, server-rendered business page.",
                422,
            )
        sections = []
        for key in (
            "json_ld",
            "title",
            "meta_description",
            "meta_keywords",
            "open_graph",
            "headings",
            "nav",
            "contact_signals",
        ):
            for page in pages:
                if page.get(key):
                    value = page[key]
                    if key == "json_ld":
                        relevant = {
                            "@type",
                            "name",
                            "legalName",
                            "description",
                            "url",
                            "address",
                            "areaServed",
                            "serviceType",
                            "category",
                            "offers",
                            "hasOfferCatalog",
                            "brand",
                            "telephone",
                        }
                        value = [
                            {name: item for name, item in node.items() if name in relevant}
                            for node in value
                        ]
                    sections.append(
                        f"{page['url']} {key}: " + json.dumps(value, ensure_ascii=False)
                    )
        # Preserve readable evidence even when JSON-LD or menus are very large.
        # Metadata keeps priority within its share; body space is shared by page.
        budget = self.settings.content_token_budget
        metadata = trim_sections(sections, int(budget * 0.6))
        body_limit = max(1, int(budget * 0.4 * 4) // len(pages))
        bodies = [
            (f"{page['url']} body: " + " ".join(page["body"]))[:body_limit]
            for page in pages
            if page["body"]
        ]
        return Extraction(pages, (metadata + "\n" + "\n".join(bodies))[: budget * 4])
