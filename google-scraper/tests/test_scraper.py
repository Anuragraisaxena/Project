from pathlib import Path

import pytest

from google_scraper.api import CustomSearchClient
from google_scraper.errors import BlockedError, GoogleScraperError
from google_scraper.scraper import GoogleScraper

FIXTURES = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, text="", status=200, url="https://www.google.com/search", payload=None):
        self.text = text
        self.status_code = status
        self.url = url
        self._payload = payload

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.proxies = {}

    def get(self, url, params=None, **kwargs):
        self.calls.append(params)
        return self.responses.pop(0)


def scraper(responses, **kwargs):
    session = FakeSession(responses)
    return GoogleScraper(session=session, sleep=lambda s: None, **kwargs), session


def test_search_paginates_and_renumbers():
    page1 = (FIXTURES / "serp_modern.html").read_text()
    page2 = (FIXTURES / "serp_basic.html").read_text()
    client, session = scraper([FakeResponse(page1), FakeResponse(page2)], country="in")
    results = client.search("python", num_results=5)
    assert len(results) == 5
    assert [r.position for r in results] == [1, 2, 3, 4, 5]
    assert results[3].url == "https://en.wikipedia.org/wiki/Web_scraping"
    assert [c["start"] for c in session.calls] == ["0", "10"]
    assert session.calls[0]["gl"] == "in"


def test_search_stops_on_empty_page():
    page1 = (FIXTURES / "serp_modern.html").read_text()
    client, session = scraper([FakeResponse(page1), FakeResponse("<html></html>")])
    assert len(client.search("python", num_results=50)) == 3
    assert len(session.calls) == 2


def test_captcha_raises_blocked():
    client, _ = scraper([FakeResponse((FIXTURES / "captcha.html").read_text())])
    with pytest.raises(BlockedError):
        client.search("python")


def test_http_429_raises_blocked():
    client, _ = scraper([FakeResponse(status=429)])
    with pytest.raises(BlockedError):
        client.search("python")


def test_server_errors_are_retried():
    page = (FIXTURES / "serp_modern.html").read_text()
    client, session = scraper([FakeResponse(status=503), FakeResponse(page)], retries=1)
    assert len(client.search("python", num_results=3)) == 3
    client, _ = scraper([FakeResponse(status=503), FakeResponse(status=503)], retries=1)
    with pytest.raises(GoogleScraperError):
        client.search("python")


def test_custom_search_client():
    items = [{"title": f"T{i}", "link": f"https://e.com/{i}", "snippet": "a\nb", "displayLink": "e.com"}
             for i in range(10)]
    session = FakeSession([
        FakeResponse(payload={"items": items}),
        FakeResponse(payload={"items": items[:2]}),
    ])
    client = CustomSearchClient("key", "cx", session=session)
    results = client.search("q", num_results=12)
    assert len(results) == 12
    assert results[0].snippet == "a b"
    assert results[11].position == 12
    assert session.calls[1]["start"] == 11 and session.calls[1]["num"] == 2


def test_custom_search_requires_credentials():
    with pytest.raises(GoogleScraperError):
        CustomSearchClient("", "cx")
