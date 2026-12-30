from pathlib import Path

from google_scraper.parser import clean_url, detect_block, parse_results

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_modern_serp():
    results = parse_results(load("serp_modern.html"))
    assert [r.url for r in results] == [
        "https://www.python.org/",
        "https://docs.python.org/3/",
        "https://developers.google.com/edu/python",
    ]
    assert [r.position for r in results] == [1, 2, 3]
    first = results[0]
    assert first.title == "Welcome to Python.org"
    assert first.snippet == "The official home of the Python Programming Language."
    assert first.displayed_url == "https://www.python.org"
    assert results[1].snippet == "Python 3.13 documentation. Welcome!"


def test_basic_serp_unwraps_redirects():
    results = parse_results(load("serp_basic.html"), start_position=11)
    assert [r.url for r in results] == [
        "https://en.wikipedia.org/wiki/Web_scraping",
        "https://www.example.com/guide?page=2",
    ]
    assert results[0].position == 11
    assert results[0].title == "Web scraping - Wikipedia"
    assert results[0].snippet.startswith("Web scraping is data scraping")


def test_clean_url():
    assert clean_url("/url?q=https://a.com/x&sa=U") == "https://a.com/x"
    assert clean_url("/search?q=foo") is None
    assert clean_url("https://www.google.co.uk/preferences") is None
    assert clean_url("https://webcache.googleusercontent.com/x") is None
    assert clean_url("https://support.google.com/websearch") == "https://support.google.com/websearch"
    assert clean_url("") is None


def test_detect_block():
    assert "CAPTCHA" in detect_block(load("captcha.html"))
    assert detect_block(load("serp_modern.html")) is None
    assert parse_results(load("captcha.html")) == []
