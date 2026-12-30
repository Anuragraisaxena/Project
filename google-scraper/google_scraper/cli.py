"""Command-line interface: ``google-scraper "query" -n 20 -f csv -o out.csv``."""

import argparse
import csv
import io
import json
import os
import sys
from typing import List, Optional, Sequence

from . import __version__
from .api import CustomSearchClient
from .browser import BrowserScraper
from .errors import BlockedError, GoogleScraperError
from .models import SearchResult
from .scraper import GoogleScraper
from .serpapi import SerpApiClient

FIELDS = ["query", "position", "title", "url", "displayed_url", "snippet"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="google-scraper",
        description="Collect Google search results as a table, JSON, JSON Lines or CSV.",
    )
    parser.add_argument("queries", nargs="*", help="search queries (or use --input)")
    parser.add_argument("-i", "--input", help="file with one query per line ('-' for stdin)")
    parser.add_argument("-n", "--num", type=int, default=10, help="results per query (default: 10)")
    parser.add_argument(
        "-f", "--format", choices=["table", "json", "jsonl", "csv"], default="table",
        help="output format (default: table)",
    )
    parser.add_argument("-o", "--output", help="write to this file instead of stdout")
    parser.add_argument(
        "-b", "--backend", choices=["html", "browser", "serpapi", "api"], default="html",
        help="'html' fetches the results page over HTTP; 'browser' renders it in headless "
             "Chromium (needs Playwright); 'serpapi' uses SerpApi (needs $SERPAPI_API_KEY); "
             "'api' uses Google's Custom Search JSON API, RETIRING on January 1, 2027: "
             "use 'serpapi' instead",
    )
    parser.add_argument("--lang", default="en", help="interface language, e.g. en, de (default: en)")
    parser.add_argument("--country", help="two-letter country code to localise results, e.g. us, in")
    parser.add_argument("--domain", default="www.google.com", help="Google domain for html/browser backends")
    parser.add_argument("--safe", action="store_true", help="enable SafeSearch")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between html requests (default: 2)")
    parser.add_argument("--proxy", help="proxy URL for html/browser backends, e.g. http://host:port")
    parser.add_argument("--chromium", default=os.environ.get("CHROMIUM_PATH"),
                        help="Chromium executable for the browser backend (default: $CHROMIUM_PATH)")
    parser.add_argument("--show-browser", action="store_true", help="run the browser backend non-headless")
    parser.add_argument("--api-key", default=os.environ.get("GOOGLE_API_KEY"),
                        help="key for the retiring api backend only (default: $GOOGLE_API_KEY)")
    parser.add_argument("--cx", default=os.environ.get("GOOGLE_CSE_ID"),
                        help="search engine ID for the retiring api backend only (default: $GOOGLE_CSE_ID)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def read_queries(args: argparse.Namespace) -> List[str]:
    queries = list(args.queries)
    if args.input:
        if args.input == "-":
            queries.extend(line.strip() for line in sys.stdin)
        else:
            with open(args.input, encoding="utf-8") as handle:
                queries.extend(line.strip() for line in handle)
    return [q for q in queries if q and not q.startswith("#")]


def make_client(args: argparse.Namespace):
    if args.backend == "api":
        return CustomSearchClient(args.api_key, args.cx, language=args.lang,
                                  country=args.country, safe=args.safe)
    if args.backend == "serpapi":
        return SerpApiClient(os.environ.get("SERPAPI_API_KEY", ""), language=args.lang,
                             country=args.country, safe=args.safe)
    options = dict(domain=args.domain, language=args.lang, country=args.country,
                   safe=args.safe, delay=args.delay, proxy=args.proxy)
    if args.backend == "browser":
        return BrowserScraper(headless=not args.show_browser, executable_path=args.chromium, **options)
    return GoogleScraper(**options)


def rows(query: str, results: Sequence[SearchResult]) -> List[dict]:
    return [{"query": query, **r.to_dict()} for r in results]


def render(records: List[dict], fmt: str) -> str:
    if fmt == "json":
        return json.dumps(records, indent=2, ensure_ascii=False) + "\n"
    if fmt == "jsonl":
        return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
        return buffer.getvalue()

    lines = []
    current = None
    for r in records:
        if r["query"] != current:
            current = r["query"]
            lines.append(f"\n== {current} ==")
        lines.append(f"{r['position']:>3}. {r['title']}\n     {r['url']}")
        if r["snippet"]:
            lines.append(f"     {r['snippet']}")
    return "\n".join(lines).lstrip("\n") + "\n"


def collect(client, queries: Sequence[str], num: int):
    records: List[dict] = []
    status = 0
    for query in queries:
        try:
            results = client.search(query, num_results=num)
        except BlockedError as exc:
            hint = ""
            if isinstance(client, GoogleScraper):
                hint = ". Slow down and try later, or switch to --backend serpapi."
            print(f"error: {exc}{hint}", file=sys.stderr)
            status = 1
            break
        except GoogleScraperError as exc:
            print(f"error: {query!r}: {exc}", file=sys.stderr)
            status = 1
            continue
        if not results:
            print(f"warning: no results parsed for {query!r}", file=sys.stderr)
        records.extend(rows(query, results))
    return records, status


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    queries = read_queries(args)
    if not queries:
        parser.error("give at least one query, or --input FILE")
    if args.num < 1:
        parser.error("--num must be at least 1")

    try:
        client = make_client(args)
    except GoogleScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        records, status = collect(client, queries, args.num)
    finally:
        close = getattr(client, "close", None)
        if close:
            close()

    output = render(records, args.format)
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="") as handle:
            handle.write(output)
        print(f"wrote {len(records)} results to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(output)
    return status
