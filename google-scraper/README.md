# google-scraper

A command-line tool and Python library that collects Google search results
(position, title, URL, displayed URL and snippet) and exports them as a table,
JSON, JSON Lines or CSV.

It has four backends:

| Backend   | How it works                                          | Needs                         |
|-----------|-------------------------------------------------------|-------------------------------|
| `html`    | Fetches the results page with `requests` and parses it | nothing extra                 |
| `browser` | Renders the results page in headless Chromium          | `playwright` + Chromium       |
| `serpapi` | [SerpApi](https://serpapi.com), a paid service that returns Google results as JSON | SerpApi key (free plan available) |
| `api`     | **Retiring January 1, 2027.** Google's Custom Search JSON API | API key + search engine ID    |

## Limits: read this first

- **Scraping results pages is against Google's terms of service.** That covers
  the `html` and `browser` backends. Keep volumes low and keep the default delay.
- **Google blocked both of those backends when they were tried from a cloud
  machine** (October 2026): `html` got a "JavaScript required" page and
  `browser` got a CAPTCHA. The tool reports a block as an error. It does not
  solve or bypass CAPTCHAs.
- **Parsing has only been tested on saved sample pages**, never on a live
  Google results page. Google changes its markup often, so check the output.
- **The `api` backend is retiring.** Google's Custom Search JSON API is
  [closed to new customers and ends on January 1, 2027](https://developers.google.com/custom-search/v1/overview).
  Use `serpapi` instead.
- **Neither `serpapi` nor `api` has been tested live**, only against made-up
  responses that follow the documentation.
- **SerpApi is not a Google product.** It collects Google's results pages
  itself. Google sued it over this, then
  [dropped the case in December 2026](https://ppc.land/google-drops-its-serpapi-lawsuit-after-363-days-and-two-dismissals/)
  but can file it again. Read [SerpApi's terms](https://serpapi.com/legal)
  before you depend on it.

## Install

```bash
pip install -e .                 # html, serpapi and api backends
pip install -e '.[browser]' && playwright install chromium   # optional: browser backend
pip install -e '.[dev]'          # tests
```

## Set up SerpApi

1. Create an account at [serpapi.com](https://serpapi.com/users/sign_up).
2. Copy your key from [Manage API key](https://serpapi.com/manage-api-key).
3. Put it in an environment variable. Never commit it to the repository.

```bash
export SERPAPI_API_KEY=...
google-scraper "coworking space bangalore" -b serpapi --country in
```

The key is only read from that variable; there is no command-line option for it.

The free plan has 250 searches a month, and paid plans start at $25 a month for
1,000 ([prices](https://serpapi.com/pricing), checked December 2026). **Each
page of about 10 results uses one search**, so `-n 30` uses three or more. The
maximum is 100 results per query. For results in Hindi, add `--lang hi`.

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

# Custom Search JSON API: stops working on January 1, 2027
export GOOGLE_API_KEY=...        # Google Cloud console → APIs & Services → Credentials
export GOOGLE_CSE_ID=...         # programmablesearchengine.google.com → search engine ID
google-scraper "climate tech startups" -b api -n 50 -f json
```

`python -m google_scraper ...` works too. Run `google-scraper --help` for all
options (`--lang`, `--domain`, `--safe`, `--delay`, `--chromium`, `--show-browser`, …).

Exit codes: `0` success, `1` a query failed, Google blocked the client or the
quota ran out, `2` bad configuration (for example missing API credentials).

## Library

```python
import os

from google_scraper import BrowserScraper, SerpApiClient, BlockedError

try:
    with BrowserScraper(country="us") as scraper:
        for r in scraper.search("python asyncio tutorial", num_results=20):
            print(r.position, r.title, r.url)
except BlockedError as exc:
    print("blocked:", exc)

client = SerpApiClient(os.environ["SERPAPI_API_KEY"], country="in")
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
