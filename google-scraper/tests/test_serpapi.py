"""Offline tests: every SerpApi response here is made up, following its documentation."""

import json

import pytest
import requests

from google_scraper import cli
from google_scraper.errors import BlockedError, GoogleScraperError
from google_scraper.serpapi import API_URL, SerpApiClient

EMPTY = {"error": "Google hasn't returned any results for this query."}


def page(first, count=10, more=True):
    data = {
        "search_metadata": {"status": "Success"},
        "organic_results": [
            {
                "position": i + 1,
                "title": f"T{first + i}",
                "link": f"https://e.com/{first + i}",
                "displayed_link": f"https://e.com › {first + i}",
                "snippet": "a\n b",
            }
            for i in range(count)
        ],
    }
    if more:
        data["serpapi_pagination"] = {"next": "https://serpapi.com/search.json?start=10"}
    return data


def reply(payload, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = (payload if isinstance(payload, str) else json.dumps(payload)).encode()
    return response


class FakeSession:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        assert url == API_URL
        self.calls.append(params)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def client(*replies, **kwargs):
    session = FakeSession(*replies)
    return SerpApiClient("secret/key", session=session, **kwargs), session


def test_maps_fields_and_sends_locale():
    api, session = client(reply(page(1)), country="IN", language="hi", safe=True)
    result = api.search("chai", num_results=3)[0]
    assert result.to_dict() == {
        "position": 1,
        "title": "T1",
        "url": "https://e.com/1",
        "snippet": "a b",
        "displayed_url": "https://e.com › 1",
    }
    sent = session.calls[0]
    assert (sent["q"], sent["gl"], sent["hl"], sent["safe"]) == ("chai", "in", "hi", "active")


def test_pages_until_enough_and_renumbers():
    # Google often shows fewer than 10 organic results on a page; page 2 repeats one URL.
    api, session = client(reply(page(1, 8)), reply(page(8, 8)))
    results = api.search("q", num_results=12)
    assert [r.position for r in results] == list(range(1, 13))
    assert len({r.url for r in results}) == 12
    assert [c["start"] for c in session.calls] == [0, 10]


def test_last_page_does_not_spend_another_search():
    api, session = client(reply(page(1, 4, more=False)))
    assert len(api.search("q", num_results=50)) == 4
    assert len(session.calls) == 1


def test_optional_fields_may_be_missing():
    data = {"organic_results": [{"title": "No link"}, {"link": "https://e.com/"}]}
    api, _ = client(reply(data))
    (result,) = api.search("q")
    assert (result.position, result.title, result.snippet, result.displayed_url) == (1, "", "", "")


def test_no_results_is_not_an_error():
    api, _ = client(reply(EMPTY))
    assert api.search("zxqj") == []


def test_quota_raises_blocked():
    api, _ = client(reply({"error": "Your account has run out of searches."}, 429))
    with pytest.raises(BlockedError, match="run out of searches"):
        api.search("q")


@pytest.mark.parametrize("response, text", [
    (reply({"error": "Invalid API key."}, 401), "HTTP 401: Invalid API key"),
    (reply("<html>bad gateway</html>", 502), "HTTP 502"),
    (reply("not json"), "not a JSON object"),
    (reply({"error": "Unsupported `xx` country."}), "Unsupported"),
])
def test_failures_raise(response, text):
    api, _ = client(response)
    with pytest.raises(GoogleScraperError, match=text) as info:
        api.search("q")
    assert not isinstance(info.value, BlockedError)


def test_key_is_never_in_errors():
    leak = requests.ConnectionError("failed: /search.json?api_key=secret%2Fkey (secret/key)")
    api, _ = client(leak)
    with pytest.raises(GoogleScraperError) as info:
        api.search("q")
    assert "secret" not in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


def test_cli_reads_key_from_environment(monkeypatch, capsys):
    monkeypatch.setenv("SERPAPI_API_KEY", "from-env")
    api = cli.make_client(cli.build_parser().parse_args(["q", "-b", "serpapi", "--country", "in"]))
    assert isinstance(api, SerpApiClient)
    assert (api.api_key, api.country) == ("from-env", "in")

    monkeypatch.delenv("SERPAPI_API_KEY")
    assert cli.main(["q", "-b", "serpapi"]) == 2
    assert "SERPAPI_API_KEY" in capsys.readouterr().err


def test_cli_quota_error_does_not_suggest_the_same_backend(capsys):
    api, _ = client(reply({"error": "Your account has run out of searches."}, 429))
    assert cli.collect(api, ["q"], 10) == ([], 1)
    err = capsys.readouterr().err
    assert "run out of searches" in err and "--backend" not in err


def test_help_marks_old_backend_as_retiring():
    text = " ".join(cli.build_parser().format_help().split())
    assert "RETIRING" in text and "January 1, 2027" in text and "serpapi" in text
