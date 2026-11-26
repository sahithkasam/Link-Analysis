# Samples and evidence

All files are real outputs. Synthetic data (the "Acme" fixture) exists only in `tests/`.

| File | Contents |
|---|---|
| `sample_1.json` to `sample_3.json` | Live API responses (26 Nov 2026, Groq `openai/gpt-oss-120b`) for Stripe, Brooklinen and Pimlico Plumbers, using the final schema. `meta` records model, tokens, LLM latency and the pages analyzed. |
| `sample_4.json` to `sample_7.json` | Live error responses: invalid URL, localhost, cloud metadata IP, nonexistent domain. HTTP statuses are in `../logs/sample_runs.json`. |
| `extractions/` | Extraction output and cleaned evidence from real sites, made without an LLM (`python -m scripts.inspect_sites`). |
| `benchmark_results.json` / `.md` | Groq benchmark (25 Nov 2026): one attempt per site, no retry or fallback. Providers without keys are marked "not measured". It ran before the per-query `platforms` list was added. |
| `benchmarks/baseline_before_seo_formatting.json` | The earlier 1/3 run that led to deterministic formatting of the SEO title and description. |
| `schema_probe_results.json` | Probe showing that Groq's strict mode rejects string-length bounds (`json_validate_failed`), which is why length limits are enforced in Pydantic. |

Website content and model outputs change between runs. Competitors are labelled AI
suggestions and need independent checking.
