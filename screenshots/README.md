# Screenshots

Unedited captures of the Chrome Swagger UI (`/docs`) taken on 26 November 2026.

| File | Shows |
|---|---|
| [01-swagger-overview.jpg](01-swagger-overview.jpg) | API title, `POST /link-analysis` endpoint and request body |
| [02-success-brand-analysis.jpg](02-success-brand-analysis.jpg) | Real HTTP 200 response for `https://stripe.com`: brand and competitor analysis |
| [03-success-cached-metadata.jpg](03-success-cached-metadata.jpg) | Same response: Groq model, cache status and the pages that were analyzed |
| [04-blocked-localhost.jpg](04-blocked-localhost.jpg) | SSRF protection: `http://localhost` rejected with HTTP 400 `BLOCKED_URL` |

Screenshots 02 and 03 show a cache hit, so the response reports zero new tokens and
zero LLM latency. Token usage and latency from fresh calls are in
[`samples/sample_1.json`](../samples/sample_1.json) to `sample_3.json`.
