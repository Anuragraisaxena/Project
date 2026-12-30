"""SerpApi backend: Google results from https://serpapi.com, as JSON.

Replaces the Custom Search JSON API backend, which Google retires on
January 1, 2027. Needs a SerpApi key. Every page of about 10 results uses one
search from the account's quota.
"""

from typing import Any, Dict, List, Optional
from urllib.parse import quote, quote_plus

import requests

from .errors import BlockedError, GoogleScraperError
from .models import SearchResult

API_URL = "https://serpapi.com/search.json"
PAGE_SIZE = 10
MAX_RESULTS = 100
NO_RESULTS = "hasn't returned any results"


class SerpApiClient:
    def __init__(
        self,
        api_key: str,
        language: str = "en",
        country: Optional[str] = None,
        safe: bool = False,
        timeout: float = 60.0,
        session: Optional[requests.Session] = None,
    ):
        if not api_key:
            raise GoogleScraperError("SerpApi needs an API key: set the SERPAPI_API_KEY environment variable")
        self.api_key = api_key
        self.language = language
        self.country = country
        self.safe = safe
        self.timeout = timeout
        self.session = session or requests.Session()

    def _redact(self, text: str) -> str:
        # SerpApi takes the key in the URL, and requests puts URLs in its errors.
        for form in {self.api_key, quote(self.api_key), quote_plus(self.api_key)}:
            text = text.replace(form, "[key]")
        return text

    def _fetch(self, query: str, start: int) -> Dict[str, Any]:
        params = {
            "engine": "google",
            "api_key": self.api_key,
            "q": query,
            "start": start,
            "hl": self.language,
            "safe": "active" if self.safe else "off",
        }
        if self.country:
            params["gl"] = self.country.lower()
        try:
            response = self.session.get(API_URL, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            # "from None": the original exception carries the URL with the key.
            raise GoogleScraperError(self._redact(f"SerpApi request failed: {exc}")) from None

        try:
            data = response.json()
        except ValueError:
            data = None
        message = data.get("error") if isinstance(data, dict) else None
        if not response.ok:
            detail = self._redact(str(message or response.text[:200]))
            error = BlockedError if response.status_code == 429 else GoogleScraperError
            raise error(f"SerpApi HTTP {response.status_code}: {detail}")
        if not isinstance(data, dict):
            raise GoogleScraperError("SerpApi returned a response that is not a JSON object")
        # An empty results page is HTTP 200 with an "error" text; it is not a failure.
        if message and NO_RESULTS not in str(message):
            raise GoogleScraperError(self._redact(f"SerpApi: {message}"))
        return data

    def search(self, query: str, num_results: int = 10) -> List[SearchResult]:
        """Return up to ``num_results`` organic results (at most 100)."""
        num_results = min(num_results, MAX_RESULTS)
        results: List[SearchResult] = []
        seen = set()
        start = 0
        while len(results) < num_results:
            data = self._fetch(query, start)
            before = len(results)
            for item in data.get("organic_results") or []:
                url = item.get("link") or ""
                if not url or url in seen:
                    continue
                seen.add(url)
                results.append(
                    SearchResult(
                        position=len(results) + 1,
                        title=item.get("title") or "",
                        url=url,
                        snippet=" ".join((item.get("snippet") or "").split()),
                        displayed_url=item.get("displayed_link") or "",
                    )
                )
            # Stop at the last page rather than spending a search on an empty one.
            if len(results) == before or not (data.get("serpapi_pagination") or {}).get("next"):
                break
            start += PAGE_SIZE
        return results[:num_results]
