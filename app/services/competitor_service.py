import httpx

from app.config import Settings


class CompetitorService:
    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self.client, self.settings = client, settings

    async def search(self, title: str, description: str) -> list[dict[str, str]]:
        key = self.settings.search_api_key.get_secret_value()
        if not key:
            return []
        try:
            response = await self.client.post(
                "https://api.tavily.com/search",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "query": f"Companies similar to {title[:150]} {description[:200]}",
                    "search_depth": "basic",
                    "max_results": 5,
                },
                timeout=10,
            )
            response.raise_for_status()
            return [
                {
                    "title": str(item.get("title", ""))[:300],
                    "url": str(item["url"]),
                    "content": str(item.get("content", ""))[:1500],
                }
                for item in response.json().get("results", [])
                if str(item.get("url", "")).startswith("https://")
            ]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return []
