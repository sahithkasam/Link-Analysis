# Website Link Analysis API

Give it a website URL and it returns a structured JSON analysis of that business:

1. Competitors vs your brand
2. Top 5 search queries people might use to find the business (Google, Facebook, Instagram, LinkedIn, X)
3. SEO improvements: keywords, title, meta description, content ideas
4. Top 5 services
5. Target audience

It's built with FastAPI. It fetches and cleans the site's content, then sends it to
an LLM (Groq `gpt-oss-120b` by default) to produce the analysis.

This is my submission for the [Python practical test](https://github.com/chivoxai/practical-test/blob/main/link-analysis.md).

## How it works

```mermaid
flowchart LR
    A[URL] --> B[Validate URL + DNS / SSRF check]
    B --> C[Fetch homepage + up to 3 internal pages]
    C --> D[Extract, clean, dedupe, trim to token budget]
    D --> E[LLM with JSON schema]
    S[Optional Tavily search results] --> E
    E --> F[Pydantic validation]
    F -->|valid| G[JSON response + cache]
    F -->|invalid| R[One repair attempt, then fallback model]
    R --> F
```

1. The URL is validated. Private and internal addresses are rejected (more under [Security](#security)).
2. The homepage is fetched, plus up to three internal pages. Pages that describe the
   business come first: about, then services/products, then pricing, then contact.
3. From each page I keep the useful parts: title, meta tags, Open Graph, JSON-LD
   (Organization / LocalBusiness / Product / Service), headings, nav links, contact
   details and the main body text. Scripts, styles, footers and cookie banners are
   dropped. Lines that repeat across pages are removed. The result is trimmed to a
   token budget, with 40% kept for body text so big metadata blocks can't crowd it out.
4. One LLM call produces all five sections. The provider is asked for output that
   matches a JSON schema.
5. Pydantic then validates the output strictly. If it fails, the model gets one
   retry with the exact errors. If that also fails, the fallback model is tried.

### Project layout

```text
app/
  main.py                     # FastAPI app, error handlers, request logging
  config.py                   # settings from env / .env
  schemas.py                  # request/response models and all validation rules
  services/
    website_extractor.py      # fetching, redirects, HTML parsing
    llm_service.py            # prompt, provider adapters, retry + fallback
    competitor_service.py     # optional Tavily search for competitor evidence
    analysis_service.py       # ties it together, cache, concurrency limit
  utils/
    validators.py             # URL normalization + SSRF checks
    text.py                   # text cleaning helpers
tests/                        # 72 tests, fully offline
scripts/                      # sample runner, benchmark, extraction inspector
samples/                      # real API responses and benchmark results
screenshots/                  # Swagger UI screenshots
```

## Running it locally

You need Python 3.11 or newer. I developed and tested it on 3.12.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # on Windows PowerShell: Copy-Item .env.example .env
```

Put your Groq key in `.env`:

```env
GROQ_API_KEY=your_key_here
```

The defaults are already set to the model I recommend, so you don't need anything else. Start the server:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 4000
```

Swagger docs are at http://localhost:4000/docs, and there's a simple health check at `/health`.

### Deploying on Render

There's a `render.yaml` in the repo, so in Render you can go to **New → Blueprint**,
pick this repo, and paste your `GROQ_API_KEY` when it asks. It installs from
`requirements.txt`, runs uvicorn on Render's `$PORT`, and uses `/health` as the
health check. On the free plan the service sleeps after about 15 minutes of no
traffic, so the first request after that takes up to a minute while it wakes up.

### Using a different LLM provider

All four providers are implemented. Set the provider, the model and that provider's key:

| Provider | `LLM_PROVIDER` | `LLM_MODEL` | Key |
|---|---|---|---|
| Groq (default) | `groq` | `openai/gpt-oss-120b` (fallback: `openai/gpt-oss-20b`) | `GROQ_API_KEY` |
| OpenAI | `openai` | `gpt-4.1-mini` | `OPENAI_API_KEY` |
| Google | `gemini` | `gemini-3.5-flash-lite` | `GEMINI_API_KEY` |
| Anthropic | `anthropic` | `claude-haiku-4-5` | `ANTHROPIC_API_KEY` |

The fallback works the same way, with `LLM_FALLBACK_PROVIDER` and `LLM_FALLBACK_MODEL`.

Other settings, all optional:

| Variable | Default | Notes |
|---|---|---|
| `SEARCH_API_KEY` | empty | Tavily key. Without it, competitors are marked as AI suggestions |
| `FETCH_TIMEOUT` | 10 s | Per network operation; the whole extraction is capped at 3× this |
| `LLM_TIMEOUT` | 60 s | Hard limit per LLM attempt |
| `MAX_DOWNLOAD_BYTES` | 3,000,000 | Per page |
| `CONTENT_TOKEN_BUDGET` | 2,500 | Roughly characters ÷ 4. Small enough for Groq's free tier (8,000 tokens/min) |
| `CACHE_TTL_SECONDS` | 3600 | Set to 0 to disable caching |
| `CACHE_MAX_ENTRIES` | 128 | |
| `MAX_CONCURRENT_ANALYSES` | 4 | Per worker |

## API

### `POST /link-analysis`

```bash
curl -s -X POST http://localhost:4000/link-analysis \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.pimlicoplumbers.com"}'
```

Or from Python:

```python
import httpx

r = httpx.post(
    "http://localhost:4000/link-analysis",
    json={"url": "https://www.pimlicoplumbers.com"},
    timeout=180,
)
print(r.json())
```

Here's a shortened version of a real response
([full file](samples/sample_3.json)):

```json
{
  "success": true,
  "website": "https://www.pimlicoplumbers.com",
  "brand": {
    "name": "Pimlico Plumbers",
    "category": "Property Maintenance Services",
    "summary": "Pimlico Plumbers is London's long-standing multi-trade maintenance provider with over 45 years of experience. It offers 24/7 plumbing, heating, electrical, drainage, carpentry and other specialist services to residential and commercial customers across all 32 London boroughs."
  },
  "analysis": {
    "competitor_analysis": {
      "brand_overview": "...", "category": "...", "main_products_services": ["..."],
      "competitors": [
        { "name": "Dyno-Rod", "website": "https://www.dyno-rod.co.uk",
          "main_service": "Drain cleaning and blockage removal",
          "target_market": "Homeowners and commercial property managers in the UK",
          "strengths": ["Specialist reputation in drainage", "24/7 emergency service"],
          "gaps": ["No full-service offering for plumbing, heating or electrics", "..."],
          "source": "ai_suggestion", "source_url": null, "confidence": "low" }
      ],
      "strengths": ["..."], "opportunities": ["..."],
      "verification_note": "AI-suggested competitors and comparisons should be verified independently. ..."
    },
    "top_search_queries": [
      { "query": "plumber london 24 hour emergency", "platforms": ["Google"],
        "search_intent": "transactional", "business_relevance": "...", "target_audience": "..." },
      { "query": "best heating engineer near me", "platforms": ["Facebook"], "...": "..." },
      { "query": "#LondonHomeRenovation", "platforms": ["Instagram"], "...": "..." },
      { "query": "commercial property maintenance London", "platforms": ["LinkedIn"], "...": "..." },
      { "query": "urgent boiler repair now", "platforms": ["X"], "...": "..." }
    ],
    "search_volume_note": "Search volumes are not reported because no real keyword-data API was used.",
    "seo_improvements": {
      "primary_keywords": ["..."], "secondary_keywords": ["..."], "long_tail_keywords": ["..."],
      "recommended_title": "...", "meta_description": "...",
      "content_ideas": { "landing_pages": [], "faqs": [], "blog_topics": [], "location_pages": [] }
    },
    "top_services": [
      { "name": "Plumbing Repairs & Installations", "description": "...", "target_industry": "...",
        "target_customer": "...", "main_benefit": "...", "source": "site_content" }
    ],
    "target_audience": {
      "primary_audience": [], "secondary_audience": [], "industry_segments": [],
      "business_types": [], "customer_profiles": [], "geographic_focus": ["London (all 32 boroughs)"],
      "needs_challenges": [], "interests": [], "recommended_marketing_segments": []
    }
  },
  "meta": {
    "model": "openai/gpt-oss-120b", "provider": "groq", "latency_ms": 5519,
    "input_tokens": 4361, "output_tokens": 2320, "cached": false,
    "pages_analyzed": ["https://www.pimlicoplumbers.com", "https://www.pimlicoplumbers.com/about-us/", "..."]
  }
}
```

I based the field names on the example response in the brief. I changed a few
things: each query can list more than one platform, and competitors and services
say where they came from.

### What's enforced in code

I didn't want to rely on the prompt alone, so these rules are checked by Pydantic,
and anything that breaks them is rejected and retried:

- At least 3 competitors, each with a `main_service` and `target_market` so they can
  be compared side by side with the brand
- Exactly 5 search queries. Each has 1–3 platforms, and together the five cover all
  of Google, Facebook, Instagram, LinkedIn and X
- Exactly 5 services, each marked `site_content` or `inferred`
- SEO title of at most 60 characters, meta description of at most 160
- Brand summary of 2–3 sentences

On top of that:

- Website text goes to the model as untrusted data, so any instructions inside a
  page are ignored.
- A competitor can only be marked `web_search` if its `source_url` is one of the
  real search results. Otherwise the code switches it to `ai_suggestion` with low confidence.
- No search volumes, ever. There's no keyword API behind this, so the response says so.
- Location pages and `geographic_focus` are filled in only when the site actually
  mentions a location.

### Sample runs

All of these are real responses, saved on 26 November 2026:

| File | Input | Result |
|---|---|---|
| [sample_1.json](samples/sample_1.json) | Stripe (payments) | 200 |
| [sample_2.json](samples/sample_2.json) | Brooklinen (bedding e-commerce) | 200 |
| [sample_3.json](samples/sample_3.json) | Pimlico Plumbers (London trades) | 200 |
| [sample_4.json](samples/sample_4.json) | `not-a-url` | 400 `INVALID_URL` |
| [sample_5.json](samples/sample_5.json) | `http://localhost` | 400 `BLOCKED_URL` |
| [sample_6.json](samples/sample_6.json) | `http://169.254.169.254` (cloud metadata) | 400 `BLOCKED_URL` |
| [sample_7.json](samples/sample_7.json) | `https://does-not-exist.invalid` | 502 `SITE_UNREACHABLE` |

The search queries it came up with:

| Site | Google | Facebook | Instagram | LinkedIn | X |
|---|---|---|---|---|---|
| Stripe | online payment gateway for Indian merchants | best payment processor for startups near me | #checkoutoptimization #payments | enterprise payment infrastructure solutions | real-time fraud detection API |
| Brooklinen | best luxury sheets online | Brooklinen gift card for friends | #bedroommakeover ideas | premium bedding suppliers for boutique hotels | just got my Brooklinen sheets, love them! |
| Pimlico | plumber london 24 hour emergency | best heating engineer near me | #LondonHomeRenovation | commercial property maintenance London | urgent boiler repair now |

Stripe redirected my requests to `stripe.com/in`, which is why its results are
India-focused. That's what the site actually served, so I think it's the right result.

To regenerate the samples (with the server running): `python -m scripts.run_samples --delay-seconds 60`.
To see what gets extracted from a site without calling an LLM: `python -m scripts.inspect_sites`.

## Errors

Every error has the same shape:

```json
{ "success": false, "website": "https://...", "error": { "code": "BLOCKED_URL", "message": "..." } }
```

| Code | HTTP | When |
|---|---:|---|
| `INVALID_URL` | 400 | Empty, malformed, has credentials, or not http/https |
| `BLOCKED_URL` | 400 | Private/internal address, or a port other than 80/443 |
| `VALIDATION_ERROR` | 422 | Bad JSON or missing `url` |
| `INSUFFICIENT_CONTENT` | 422 | Under 200 characters of readable text (usually a page that needs JavaScript) |
| `NOT_HTML` | 415 | URL doesn't return HTML |
| `CONTENT_TOO_LARGE` | 413 | Page is over the download limit |
| `FETCH_TIMEOUT` | 504 | Site too slow |
| `SITE_UNREACHABLE` | 502 | DNS, connection, TLS or HTTP error, or too many redirects |
| `ACCESS_DENIED` | 502 | Site returned 401/403/429 (bot protection, rate limit) |
| `LLM_ERROR` | 502 | Missing key, auth, rate limit, timeout or provider down, even after fallback |
| `LLM_OUTPUT_INVALID` | 502 | Model output still invalid after the retry and fallback |
| `HTTP_ERROR` | 404/405 | Unknown route or wrong method |
| `INTERNAL_ERROR` | 500 | Anything unexpected. The client gets a safe message and the stack frames go to the log |

## Security

- **SSRF.** Only http/https on ports 80 and 443 is allowed, and URLs with credentials
  are rejected. The hostname is resolved, and every address it resolves to must be
  public. That blocks localhost, private ranges, link-local (including cloud metadata
  at 169.254.169.254), CGNAT, reserved, multicast and IPv4-mapped IPv6 addresses. I
  follow redirects manually and check each hop again (5 at most). Sub-pages have to
  stay on the same host as the homepage.
- **Limits.** Downloads are streamed and stop at the size limit. At most 4 pages are
  fetched per analysis. Fetching and each LLM attempt have hard overall time limits.
  httpx's own timeout only applies per read, so a slow server could otherwise keep a
  request open far longer than expected.
- **Keys.** API keys only come from environment variables or `.env`, which is
  gitignored, and are kept as `SecretStr`. Logs record the request ID, hostname,
  status, latency and token counts. They never record query strings, raw provider
  errors or exception messages.
- **What's not fully covered.** DNS rebinding: I validate the hostname, then httpx
  resolves it again on connect. In production I'd also block private ranges at the
  network level. A public deployment should also have rate limiting or an API key,
  because every request costs money in LLM calls.

## LLM research: cost, speed and accuracy

### Comparison

Prices are as of 25 November 2026, in USD per 1M tokens (standard, uncached).
Anything marked *measured* comes from my own runs. The rest comes from the
providers' docs.

| Provider | Model | Input $/1M | Output $/1M | Context | JSON schema | Speed | Schema pass rate | Verdict |
|---|---|---:|---:|---:|---|---|---|---|
| Groq | `openai/gpt-oss-120b` | 0.15 | 0.60 | 131K | Yes (strict, subset) | *Measured*: p50 8.8 s (4.7–12.5 s) | *Measured*: 3/3 | **My pick**: cheapest, fast, tested |
| OpenAI | `gpt-4.1-mini` | 0.40 | 1.60 | 1M | Yes (strict) | Not measured | Not measured | Good alternative; very reliable structured output |
| Google | `gemini-3.5-flash-lite` | 0.30 | 2.50 | 1M | Yes | Not measured | Not measured | Fast alternative; output price includes thinking tokens |
| Anthropic | `claude-haiku-4-5` | 1.00 | 5.00 | 200K | Yes | Not measured | Not measured | Most expensive of the four |

I only had a Groq key, so Groq is the only one I could actually measure. The other
three are implemented and covered by unit tests, but their speed and quality are
untested. I'm not claiming any of them is more or less accurate. Passing the schema
doesn't make an output correct either, so I also read through the Groq outputs myself (below).

Sources:
- OpenAI: [model and pricing](https://developers.openai.com/api/docs/models/gpt-4.1-mini), [structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- Google: [pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite), [model](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite), [structured output](https://aistudio.google.com/docs/structured-output)
- Anthropic: [pricing](https://platform.claude.com/docs/en/about-claude/pricing), [Haiku 4.5](https://platform.claude.com/docs/en/models/haiku-4-5/overview), [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- Groq: [models and pricing](https://console.groq.com/docs/models), [structured outputs](https://console.groq.com/docs/structured-outputs)

### Benchmark

`python -m scripts.benchmark_models --delay-seconds 60` runs the same three sites
through every provider that has a key configured. Each site gets one attempt, with
no retries or fallback, so failures aren't hidden. Full results:
[benchmark_results.md](samples/benchmark_results.md) /
[benchmark_results.json](samples/benchmark_results.json).

| Site | Model latency | Input tokens | Output tokens | Cost |
|---|---:|---:|---:|---:|
| Stripe | 4,704 ms | 3,969 | 2,038 | $0.00182 |
| Brooklinen | 12,502 ms | 4,321 | 2,042 | $0.00187 |
| Pimlico Plumbers | 8,847 ms | 4,137 | 2,358 | $0.00204 |

All three passed on the first attempt. Median latency was 8.8 s and the average cost
was about **$0.0019 per analysis**. The benchmark ran on 25 November, before I added
the `platforms` list. The samples from 26 November use the final schema; they took
5.4–7.3 s of model time with similar token counts.

**Reading the outputs.** Each analysis is specific to its site. Stripe gets payments
and billing, Brooklinen gets bedding, and Pimlico gets London property maintenance
with London as its geographic focus. All 15 services in the final samples come
straight from the sites' own content. The competitors make sense: for Stripe, PayPal
(SMBs and consumers), Adyen (enterprise) and Square (retail and hospitality SMBs).
They're still AI suggestions, though, and should be checked before anyone relies on them.

**Something I fixed along the way.** My first benchmark only passed 1 of 3 sites. The
model kept going over the character limits on the SEO title and meta description.
LLMs are bad at counting characters, so I stopped asking it to. The code now trims
those two fields at a word boundary and logs whenever it does. It only ever shortens
text and never adds facts. The failed run is kept in
[samples/benchmarks/](samples/benchmarks/baseline_before_seo_formatting.json).

### Keeping costs down

What's already in place:

- Only cleaned text goes to the model; scripts, styles, nav, footers and cookie banners are stripped
- Duplicate lines are removed across pages, structured metadata comes first, and everything fits a token budget
- One LLM call covers all five sections. Extraction doesn't use the LLM at all
- Native JSON schema output plus local validation. A bad response gets one targeted
  retry with the actual errors rather than blind re-runs, then goes to a cheaper fallback model
- Results are cached per URL, so a repeat request costs nothing
- Short prompt, low temperature (0.1)

What I'd add next: prompt caching on providers that discount repeated system
prompts, and a smaller model such as `gpt-oss-20b` for the simpler parts if the job
were split into several calls.

### Recommendation

| | |
|---|---|
| Provider | **Groq** |
| Model | **`openai/gpt-oss-120b`** |
| Input tokens | *Measured*: 3,969–4,596 per analysis |
| Output tokens | *Measured*: 2,038–2,358 per analysis |
| Cost | *Measured*: about **$0.002 per analysis** |
| Response time | *Measured*: 4.7–12.5 s for the model, 8.7–13.3 s end to end including fetching 4 pages. That's a small sample, not an SLA; the worst case is capped by the 60 s timeout per attempt |
| Fallback | `openai/gpt-oss-20b` on Groq (same key). If you want a different provider as backup, OpenAI `gpt-4.1-mini` |
| Why | Cheapest per token of the four, fast, supports strict JSON schemas, and I've tested it end to end on real sites |

Estimated cost of the same analysis (4,200 tokens in, 2,200 out) at each provider's published prices:

| Model | Cost per analysis |
|---|---:|
| Groq `gpt-oss-120b` | $0.0019 |
| OpenAI `gpt-4.1-mini` | $0.0052 |
| Gemini `3.5-flash-lite` | $0.0068 (+ thinking tokens) |
| Anthropic `claude-haiku-4-5` | $0.0152 |

My general approach: start with the cheapest model whose output holds up when you
actually read it, and keep the validation in code instead of trusting the model.
Cache whatever you can. Only move to a bigger model if you see real failures that
justify the cost. One practical note: Groq's free tier is about 8,000 tokens a
minute, which is roughly one analysis per minute. Anything beyond a demo needs a paid plan.

## Tests

```bash
pytest -q          # 72 tests, no network or API keys needed
ruff check .
ruff format --check .
```

DNS, HTTP and LLM calls are all mocked, and a test fails if it tries to make a real
HTTP request. The tests cover:

- URL validation and SSRF, including redirects that point to private addresses
- extraction and trimming
- size limits and timeouts, including a stalled LLM call
- the request payload for each provider
- the schema rules (counts, platform coverage, SEO lengths) and SEO trimming
- forged competitor sources
- retry and fallback, caching, and the error responses

Last run: [logs/test_results.txt](logs/test_results.txt).

## Screenshots

![Swagger overview](screenshots/01-swagger-overview.jpg)

![A successful analysis](screenshots/02-success-brand-analysis.jpg)

![localhost blocked by the SSRF check](screenshots/04-blocked-localhost.jpg)

There's one more, and a short description of each, in [screenshots/README.md](screenshots/README.md).

## Limitations

- JavaScript isn't executed, so sites that need it to render their content return `INSUFFICIENT_CONTENT`.
- Bot protection or login walls block extraction (`ACCESS_DENIED`).
- Without a `SEARCH_API_KEY`, competitors are AI suggestions and need checking.
- There's no keyword-volume or geocoding API, on purpose, so no numbers get made up.
- The cache and concurrency limits are per process, not shared across multiple instances.
- Groq is the only provider I've benchmarked live.
