"""Headless-browser backend for when Google refuses plain HTTP clients.

Google serves a "JavaScript required" page to clients that cannot run
scripts, so this backend loads the results page in headless Chromium via
Playwright and hands the rendered HTML to the same parser.

Requires ``pip install playwright`` and ``playwright install chromium``.
"""

import time
from typing import Optional
from urllib.parse import urlencode

from .errors import BlockedError, GoogleScraperError
from .scraper import GoogleScraper


class BrowserScraper(GoogleScraper):
    def __init__(self, *args, headless: bool = True, executable_path: Optional[str] = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.headless = headless
        self.executable_path = executable_path
        self._playwright = None
        self._browser = None
        self._page = None

    def _ensure_page(self):
        if self._page is not None:
            return self._page
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise GoogleScraperError(
                "the browser backend needs Playwright: pip install playwright && playwright install chromium"
            ) from exc
        self._playwright = sync_playwright().start()
        launch = {"headless": self.headless}
        if self.executable_path:
            launch["executable_path"] = self.executable_path
        proxy = self.session.proxies.get("https")
        if proxy:
            launch["proxy"] = {"server": proxy}
        self._browser = self._playwright.chromium.launch(**launch)
        context = self._browser.new_context(
            user_agent=self._headers()["User-Agent"],
            locale=self.language,
        )
        context.add_cookies([{"name": "CONSENT", "value": "YES+", "domain": ".google.com", "path": "/"}])
        self._page = context.new_page()
        return self._page

    def fetch_page(self, query: str, start: int = 0) -> str:
        page = self._ensure_page()
        self._throttle()
        self._last_request = time.monotonic()
        url = f"{self.base_url}?{urlencode(self._params(query, start))}"
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout * 1000)
            try:
                page.wait_for_selector("#search, #rso, form[action*='sorry']", timeout=self.timeout * 1000)
            except Exception:
                pass  # fall through and let the parser / block detector decide
        except Exception as exc:
            raise GoogleScraperError(f"browser navigation failed: {exc}") from exc
        if "/sorry/" in page.url:
            raise BlockedError("Google returned a CAPTCHA (unusual traffic detected)")
        return page.content()

    def close(self) -> None:
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
        self._browser = self._playwright = self._page = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
