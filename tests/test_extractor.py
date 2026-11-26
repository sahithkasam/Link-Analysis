import httpx
import pytest
import respx

from app.config import Settings
from app.errors import AnalysisError
from app.services.website_extractor import WebsiteExtractor, page_priority, parse_html
from app.utils.text import trim_sections

HTML = """<html lang='en'><head><title>Acme analytics</title>
<meta name='description' content='Business reports'><meta property='og:title' content='Acme'>
<script type='application/ld+json'>{"@type":"Organization","name":"Acme"}</script>
<style>bad-style</style></head><body><nav><a href='/services'>Our services</a></nav>
<main><h1>Analytics for retailers</h1><h2>Inventory reports</h2>
<p>We provide inventory analysis, sales dashboards and customer reporting for retail teams.
Our reporting platform helps shop owners understand their daily sales, identify inventory
shortages and track customer retention. Teams can export reports and collaborate.</p>
<p>Repeated paragraph.</p><p>Repeated paragraph.</p></main><script>bad-script</script>
<address>London</address><a href='tel:+44123456789'>Call</a></body></html>"""


def test_hub_pages_prioritized_over_promotions():
    links = [
        "https://example.com/products/sale-item?variant=123",
        "https://example.com/services/plumbing/emergency",
        "https://example.com/about",
        "https://example.com/services",
        "https://example.com/pricing",
    ]
    assert sorted(links, key=page_priority)[:3] == links[2:]


def test_parse():
    page = parse_html(HTML, "https://example.com")
    assert page["title"] == "Acme analytics"
    assert page["meta_description"] == "Business reports"
    assert page["json_ld"][0]["name"] == "Acme"
    assert page["headings"] == ["Analytics for retailers", "Inventory reports"]
    assert page["nav"] == ["Our services"]
    assert page["body"].count("Repeated paragraph.") == 1
    assert "bad-script" not in str(page["body"])
    assert "bad-style" not in str(page["body"])
    assert page["contact_signals"]["addresses"] == ["London"]
    assert len(trim_sections(["x" * 1000], 10)) == 40


@respx.mock
async def test_extract_and_skip_failed_subpage():
    respx.get("https://example.com/").respond(200, text=HTML, headers={"content-type": "text/html"})
    respx.get("https://example.com/services").respond(403)
    async with httpx.AsyncClient() as client:
        result = await WebsiteExtractor(client, Settings(_env_file=None)).extract(
            "https://example.com"
        )
    assert len(result.pages) == 1
    assert "Acme" in result.content


@respx.mock
async def test_redirect_private():
    respx.get("https://example.com/").respond(302, headers={"location": "http://127.0.0.1"})
    async with httpx.AsyncClient() as client:
        with pytest.raises(AnalysisError, match="Private"):
            await WebsiteExtractor(client, Settings(_env_file=None)).fetch("https://example.com")


@pytest.mark.parametrize(
    "status,headers,text,code",
    [
        (200, {"content-type": "application/pdf"}, "pdf", "NOT_HTML"),
        (403, {}, "", "ACCESS_DENIED"),
        (500, {}, "", "SITE_UNREACHABLE"),
        (200, {"content-type": "text/html"}, "x" * 2000, "CONTENT_TOO_LARGE"),
    ],
)
@respx.mock
async def test_fetch_errors(status, headers, text, code):
    respx.get("https://example.com/").respond(status, headers=headers, text=text)
    async with httpx.AsyncClient() as client:
        with pytest.raises(AnalysisError) as exc:
            await WebsiteExtractor(client, Settings(_env_file=None, max_download_bytes=1000)).fetch(
                "https://example.com"
            )
    assert exc.value.code == code


@respx.mock
async def test_timeout():
    respx.get("https://example.com/").mock(side_effect=httpx.ReadTimeout("test"))
    async with httpx.AsyncClient() as client:
        with pytest.raises(AnalysisError) as exc:
            await WebsiteExtractor(client, Settings(_env_file=None)).fetch("https://example.com")
    assert exc.value.code == "FETCH_TIMEOUT"


@respx.mock
async def test_cross_page_deduplication_and_budget():
    for path in ("/", "/services"):
        respx.get("https://example.com" + path).respond(
            200, text=HTML, headers={"content-type": "text/html"}
        )
    async with httpx.AsyncClient(trust_env=False) as client:
        result = await WebsiteExtractor(
            client, Settings(_env_file=None, content_token_budget=256)
        ).extract("https://example.com")
    assert len(result.pages) == 2
    assert not result.pages[1]["body"]
    assert len(result.content) <= 1024
    assert " body: " in result.content


@respx.mock
async def test_thin_content():
    respx.get("https://example.com/").respond(
        200, text="<html><body>Loading...</body></html>", headers={"content-type": "text/html"}
    )
    async with httpx.AsyncClient(trust_env=False) as client:
        with pytest.raises(AnalysisError) as error:
            await WebsiteExtractor(client, Settings(_env_file=None)).extract("https://example.com")
    assert error.value.code == "INSUFFICIENT_CONTENT"
