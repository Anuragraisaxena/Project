# google-scraper

A command-line tool and Python library that collects Google search results
(position, title, URL, displayed URL and snippet) and exports them as a table,
JSON, JSON Lines or CSV.

It has three backends:

| Backend   | How it works                                          | Needs                         |
|-----------|-------------------------------------------------------|-------------------------------|
| `html`    | Fetches the results page with `requests` and parses it | nothing extra                 |
| `browser` | Renders the results page in headless Chromium          | `playwright` + Chromium       |
| `api`     | Official Custom Search JSON API                        | API key + search engine ID    |

## Limits: read this first

- **Scraping results pages is against Google's terms of service.** That covers
  the `html` and `browser` backends. Keep volumes low and keep the default delay.
- **Google blocked both of those backends when they were tried from a cloud
  machine** (October 2026): `html` got a "JavaScript required" page and
  `browser` got a CAPTCHA. The tool reports a block as an error. It does not
  solve or bypass CAPTCHAs.
- **Parsing has only been tested on saved sample pages**, never on a live
  Google results page. Google changes its markup often, so check the output.
- **The API behind the `api` backend is being retired.** Google says users of
  the Custom Search JSON API must
  [move to an alternative by January 1, 2027](https://programmablesearchengine.googleblog.com/).
  This backend has only been tested against fake responses.

## Install

```bash
pip install -e .                 # html + api backends
pip install -e '.[browser]' && playwright install chromium   # optional: browser backend
pip install -e '.[dev]'          # tests
```

## Usage

```bash
# Top 10 results, printed as a table
google-scraper "best python web frameworks"

# 30 results as CSV, localised to India
google-scraper "coworking space bangalore" -n 30 --country in -f csv -o results.csv

# Many queries from a file (one per line, '#' for comments), as JSON Lines
google-scraper -i queries.txt -n 20 -f jsonl -o results.jsonl

# Headless browser backend, through a proxy
google-scraper "site:github.com scraper" -b browser --proxy http://user:pass@host:8080

# Official API, being retired (up to 100 results per query)
export GOOGLE_API_KEY=...        # Google Cloud console → APIs & Services → Credentials
export GOOGLE_CSE_ID=...         # programmablesearchengine.google.com → search engine ID
google-scraper "climate tech startups" -b api -n 50 -f json
```

`python -m google_scraper ...` works too. Run `google-scraper --help` for all
options (`--lang`, `--domain`, `--safe`, `--delay`, `--chromium`, `--show-browser`, …).

Exit codes: `0` success, `1` a query failed or Google blocked the client,
`2` bad configuration (for example missing API credentials).

## Library

```python
from google_scraper import GoogleScraper, BrowserScraper, CustomSearchClient, BlockedError

try:
    with BrowserScraper(country="us") as scraper:
        for r in scraper.search("python asyncio tutorial", num_results=20):
            print(r.position, r.title, r.url)
except BlockedError as exc:
    print("blocked:", exc)

client = CustomSearchClient(api_key="...", cx="...")
results = client.search("python asyncio tutorial", num_results=20)

# Already have a saved results page? Parse it directly:
from google_scraper import parse_results
results = parse_results(open("serp.html").read())
```

## Output fields

`query`, `position`, `title`, `url`, `displayed_url`, `snippet`.

## Tests

```bash
pytest
```

Tests use saved HTML fixtures and fake HTTP sessions; they never contact Google.
