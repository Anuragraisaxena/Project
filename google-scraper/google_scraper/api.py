"""Google Custom Search JSON API backend (retiring).

Google closed this API to new customers and discontinues it on January 1, 2027.
Use :class:`google_scraper.serpapi.SerpApiClient` instead.

Needs an API key (Google Cloud console) and a Programmable Search Engine ID
("cx"). The API returns at most 10 results per call and 100 per query.
"""

from typing import List, Optional

import requests

from .errors import BlockedError, GoogleScraperError
from .models import SearchResult

API_URL = "https://www.googleapis.com/customsearch/v1"
MAX_RESULTS = 100


class CustomSearchClient:
    def __init__(
        self,
        api_key: str,
        cx: str,
        language: str = "en",
        country: Optional[str] = None,
        safe: bool = False,
        timeout: float = 15.0,
        session: Optional[requests.Session] = None,
    ):
        if not api_key or not cx:
            raise GoogleScraperError("Custom Search needs both an API key and a search engine ID (cx)")
        self.api_key = api_key
        self.cx = cx
        self.language = language
        self.country = country
        self.safe = safe
        self.timeout = timeout
        self.session = session or requests.Session()

    def search(self, query: str, num_results: int = 10) -> List[SearchResult]:
        num_results = min(num_results, MAX_RESULTS)
        results: List[SearchResult] = []
        while len(results) < num_results:
            params = {
                "key": self.api_key,
                "cx": self.cx,
                "q": query,
                "num": min(10, num_results - len(results)),
                "start": len(results) + 1,
                "hl": self.language,
                "safe": "active" if self.safe else "off",
            }
            if self.country:
                params["gl"] = self.country
            try:
                response = self.session.get(API_URL, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                raise GoogleScraperError(f"Custom Search request failed: {exc}") from exc
            if response.status_code == 429:
                raise BlockedError("Custom Search quota exceeded (HTTP 429)")
            if not response.ok:
                try:
                    message = response.json()["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    message = response.text[:200]
                raise GoogleScraperError(f"Custom Search HTTP {response.status_code}: {message}")

            items = response.json().get("items") or []
            if not items:
                break
            for item in items:
                results.append(
                    SearchResult(
                        position=len(results) + 1,
                        title=item.get("title", ""),
                        url=item.get("link", ""),
                        snippet=" ".join(item.get("snippet", "").split()),
                        displayed_url=item.get("displayLink", ""),
                    )
                )
        return results[:num_results]
