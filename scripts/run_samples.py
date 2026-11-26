"""Run against the local API; preserve real outputs without fabricating success."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

DEFAULT_SITES = [
    "https://stripe.com",
    "https://www.brooklinen.com",
    "https://www.pimlicoplumbers.com",
]
ERROR_SITES = [
    "not-a-url",
    "http://localhost",
    "http://169.254.169.254",
    "https://does-not-exist.invalid",
]


async def run(base_url: str, sites: list[str], delay_seconds: float = 0) -> None:
    samples = Path("samples")
    logs = Path("logs")
    await asyncio.to_thread(samples.mkdir, exist_ok=True)
    await asyncio.to_thread(logs.mkdir, exist_ok=True)
    events = []
    async with httpx.AsyncClient(timeout=300, trust_env=False) as client:
        for index, site in enumerate(sites + ERROR_SITES):
            if index and index < len(sites) and delay_seconds:
                await asyncio.sleep(delay_seconds)
            response = await client.post(
                base_url.rstrip("/") + "/link-analysis", json={"url": site}
            )
            data = response.json()
            name = f"sample_{index + 1}.json"
            (samples / name).write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            event = {
                "date": datetime.now(UTC).isoformat(),
                "website": site,
                "status": response.status_code,
                "success": data.get("success"),
                "file": name,
            }
            events.append(event)
            print(json.dumps(event), flush=True)
    (logs / "sample_runs.json").write_text(json.dumps(events, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:4000")
    parser.add_argument("--sites", nargs="+", default=DEFAULT_SITES)
    parser.add_argument("--delay-seconds", type=float, default=0)
    args = parser.parse_args()
    asyncio.run(run(args.base_url, args.sites, args.delay_seconds))
