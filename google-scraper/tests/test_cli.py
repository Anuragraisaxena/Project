import csv
import io
import json

from google_scraper import cli
from google_scraper.models import SearchResult


class StubClient:
    def search(self, query, num_results=10):
        return [SearchResult(i + 1, f"{query} {i}", f"https://e.com/{query}/{i}", "snip")
                for i in range(num_results)]


def run(monkeypatch, capsys, argv):
    monkeypatch.setattr(cli, "make_client", lambda args: StubClient())
    code = cli.main(argv)
    return code, capsys.readouterr()


def test_json_output(monkeypatch, capsys):
    code, out = run(monkeypatch, capsys, ["a", "b", "-n", "2", "-f", "json"])
    assert code == 0
    data = json.loads(out.out)
    assert [(r["query"], r["position"]) for r in data] == [("a", 1), ("a", 2), ("b", 1), ("b", 2)]


def test_csv_output_from_input_file(monkeypatch, capsys, tmp_path):
    queries = tmp_path / "q.txt"
    queries.write_text("first\n# comment\n\nsecond\n")
    code, out = run(monkeypatch, capsys, ["-i", str(queries), "-n", "1", "-f", "csv"])
    assert code == 0
    rows = list(csv.DictReader(io.StringIO(out.out)))
    assert [r["query"] for r in rows] == ["first", "second"]
    assert list(rows[0]) == cli.FIELDS


def test_table_output_to_file(monkeypatch, capsys, tmp_path):
    target = tmp_path / "out.txt"
    code, out = run(monkeypatch, capsys, ["hello", "-n", "1", "-o", str(target)])
    assert code == 0
    assert "wrote 1 results" in out.err
    assert "== hello ==" in target.read_text()


def test_api_backend_without_credentials(monkeypatch, capsys):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CSE_ID", raising=False)
    code = cli.main(["q", "-b", "api", "--api-key", "", "--cx", ""])
    assert code == 2
    assert "API key" in capsys.readouterr().err


def test_make_client_selects_backend():
    from google_scraper.browser import BrowserScraper
    from google_scraper.scraper import GoogleScraper

    html = cli.make_client(cli.build_parser().parse_args(["q", "--country", "us"]))
    assert type(html) is GoogleScraper and html.country == "us"
    browser = cli.make_client(cli.build_parser().parse_args(["q", "-b", "browser", "--show-browser"]))
    assert isinstance(browser, BrowserScraper) and browser.headless is False
    browser.close()  # no browser was launched, so this must be a no-op
