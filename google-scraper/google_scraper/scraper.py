"""Fetch Google result pages over HTTP and parse them.

Google rate-limits automated traffic aggressively and its terms of service
restrict scraping. Keep volumes low, keep the delay between requests, and
stop when Google blocks the client.
"""

import random
import time
from typing import Callable, Dict, List, Optional

import requests

from .errors import BlockedError, GoogleScraperError
from .models import SearchResult
from .parser import detect_block, parse_results

USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
)

PAGE_SIZE = 10


class GoogleScraper:
    def __init__(
        self,
        domain: str = "www.google.com",
        language: str = "en",
        country: Optional[str] = None,
        safe: bool = False,
        delay: float = 2.0,
        jitter: float = 1.0,
        timeout: float = 15.0,
        retries: int = 2,
        proxy: Optional[str] = None,
        user_agent: Optional[str] = None,
        session: Optional[requests.Session] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.base_url = f"https://{domain}/search"
        self.language = language
        self.country = country
        self.safe = safe
        self.delay = delay
        self.jitter = jitter
        self.timeout = timeout
        self.retries = retries
        self.user_agent = user_agent
        self.session = session or requests.Session()
        if proxy:
            self.session.proxies.update({"http": proxy, "https": proxy})
        self._sleep = sleep
        self._last_request = 0.0

    def _params(self, query: str, start: int) -> Dict[str, str]:
        params = {"q": query, "hl": self.language, "num": str(PAGE_SIZE), "start": str(start)}
        if self.country:
            params["gl"] = self.country
        if self.safe:
            params["safe"] = "active"
        return params

    def _headers(self) -> Dict[str, str]:
        return {
            "User-Agent": self.user_agent or random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": f"{self.language},en;q=0.8",
        }

    def _throttle(self) -> None:
        if not self._last_request:
            return
        wait = self.delay + random.uniform(0, self.jitter) - (time.monotonic() - self._last_request)
        if wait > 0:
            self._sleep(wait)

    def fetch_page(self, query: str, start: int = 0) -> str:
        """Return the raw HTML of one results page."""
        last_error: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            self._throttle()
            self._last_request = time.monotonic()
            try:
                response = self.session.get(
                    self.base_url,
                    params=self._params(query, start),
                    headers=self._headers(),
                    # The consent cookie skips the EU cookie interstitial.
                    cookies={"CONSENT": "YES+"},
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_error = exc
            else:
                if response.status_code == 429 or "/sorry/" in response.url:
                    raise BlockedError("Google rate-limited this client (HTTP 429 / CAPTCHA)")
                if response.ok:
                    return response.text
                last_error = GoogleScraperError(f"HTTP {response.status_code} from Google")
            if attempt < self.retries:
                self._sleep(2 ** attempt * self.delay)
        raise GoogleScraperError(f"Request failed after {self.retries + 1} attempts: {last_error}")

    def search(self, query: str, num_results: int = 10) -> List[SearchResult]:
        """Return up to ``num_results`` organic results, paging as needed."""
        results: List[SearchResult] = []
        seen = set()
        start = 0
        while len(results) < num_results:
            html = self.fetch_page(query, start)
            page = parse_results(html, start_position=len(results) + 1)
            if not page:
                reason = detect_block(html)
                if reason and not results:
                    raise BlockedError(reason)
                break
            new = [r for r in page if r.url not in seen]
            if not new:
                break
            for result in new:
                seen.add(result.url)
                result.position = len(results) + 1
                results.append(result)
            start += PAGE_SIZE
        return results[:num_results]
