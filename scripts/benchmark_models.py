"""Benchmark first-attempt schema validity; do not hide failures with retries."""

import argparse
import asyncio
import json
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.schemas import LLMOutput
from app.services.llm_service import LLMService, build_prompt, validate_completion
from app.services.website_extractor import WebsiteExtractor

MODELS = [
    ("groq", "openai/gpt-oss-120b", 0.15, 0.60),
    ("openai", "gpt-4.1-mini", 0.40, 1.60),
    ("gemini", "gemini-3.5-flash-lite", 0.30, 2.50),
    ("anthropic", "claude-haiku-4-5", 1.00, 5.00),
]
SITES = ["https://stripe.com", "https://www.brooklinen.com", "https://www.pimlicoplumbers.com"]


async def run(sites: list[str], delay_seconds: float = 0) -> None:
    settings = Settings()
    rows = []
    async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
        extractor = WebsiteExtractor(client, settings)
        llm = LLMService(client, settings)
        evidence = {}
        for provider, model, input_price, output_price in MODELS:
            row = {
                "provider": provider,
                "model": model,
                "pricing_checked": "2026-11-25",
                "input_usd_per_million": input_price,
                "output_usd_per_million": output_price,
                "status": "not measured — estimate only",
                "runs": [],
                "p50_latency_ms": None,
                "schema_validity_rate": None,
                "raw_schema_validity_rate": None,
                "mean_cost_usd": None,
            }
            if settings.key(provider):
                row["status"] = "measured"
                if delay_seconds:
                    await asyncio.sleep(delay_seconds)
                for site in sites:
                    if row["runs"] and delay_seconds:
                        await asyncio.sleep(delay_seconds)
                    record = {"website": site, "schema_valid": False, "raw_schema_valid": False}
                    try:
                        if site not in evidence:
                            evidence[site] = await extractor.extract(site)
                        start = time.perf_counter()
                        completion = await llm.complete(
                            provider,
                            model,
                            build_prompt(evidence[site].content, []),
                        )
                        record.update(
                            latency_ms=round((time.perf_counter() - start) * 1000),
                            input_tokens=completion.input_tokens,
                            output_tokens=completion.output_tokens,
                            cost_usd=(
                                completion.input_tokens * input_price
                                + completion.output_tokens * output_price
                            )
                            / 1_000_000,
                        )
                        try:
                            try:
                                LLMOutput.model_validate_json(completion.text)
                                record["raw_schema_valid"] = True
                            except ValidationError:
                                pass
                            output, normalizations = validate_completion(completion.text)
                            record["schema_valid"] = True
                            record["normalizations"] = normalizations
                            record["output"] = output.model_dump()
                        except ValidationError:
                            record["error"] = "LLM_OUTPUT_INVALID"
                    except Exception as exc:
                        record["error"] = type(exc).__name__
                        if isinstance(exc, httpx.HTTPStatusError):
                            record["http_status"] = exc.response.status_code
                            try:
                                record["provider_error_code"] = (
                                    exc.response.json().get("error", {}).get("code")
                                )
                            except ValueError:
                                pass
                    row["runs"].append(record)
                    print(
                        json.dumps(
                            {
                                "model": model,
                                "website": site,
                                "schema_valid": record["schema_valid"],
                                "error": record.get("error"),
                            }
                        ),
                        flush=True,
                    )
                completions = [run for run in row["runs"] if "latency_ms" in run]
                if completions:
                    row["p50_latency_ms"] = statistics.median(
                        run["latency_ms"] for run in completions
                    )
                    row["mean_cost_usd"] = statistics.mean(run["cost_usd"] for run in completions)
                row["end_to_end_success_rate"] = sum(
                    run["schema_valid"] for run in row["runs"]
                ) / len(sites)
                # Conservatively include rejected generations and provider/fetch failures.
                row["schema_validity_rate"] = row["end_to_end_success_rate"]
                row["raw_schema_validity_rate"] = sum(
                    run["raw_schema_valid"] for run in row["runs"]
                ) / len(sites)
            rows.append(row)
    directory = Path("samples")
    await asyncio.to_thread(directory.mkdir, exist_ok=True)
    (directory / "benchmark_results.json").write_text(
        json.dumps(
            {
                "run_at": datetime.now(UTC).isoformat(),
                "method": (
                    "One attempt per model per site; no retries or fallback. "
                    "Identical runtime prompt and SEO formatter. Raw and final schema validity "
                    "are reported separately; all failures count in both denominators. "
                    "Schema validity does not measure factual accuracy."
                ),
                "models": rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    lines = [
        "| Model | Status | p50 returned completion ms | Raw schema validity | "
        "Final first-attempt success | "
        "Mean cost per returned completion USD |",
        "|---|---|---:|---:|---:|---:|",
    ]
    lines.extend(
        f"| {row['model']} | {row['status']} | {row['p50_latency_ms']} "
        f"| {row['raw_schema_validity_rate']} "
        f"| {row['schema_validity_rate']} | {row['mean_cost_usd']} |"
        for row in rows
    )
    (directory / "benchmark_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sites", nargs="+", default=SITES)
    parser.add_argument("--delay-seconds", type=float, default=0)
    args = parser.parse_args()
    if not 3 <= len(args.sites) <= 5:
        parser.error("Provide 3–5 websites for a comparable benchmark.")
    asyncio.run(run(args.sites, args.delay_seconds))
