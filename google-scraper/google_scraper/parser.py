"""Extract organic results from a Google search results page.

Google's markup changes often and differs between the JavaScript and the
basic (no-JS) versions of the page, so the parser anchors on things that are
stable across both: every organic result is a link wrapping (or next to) an
``<h3>`` title, and Google-internal links can be recognised by their host.
"""

import re
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, Tag

from .models import SearchResult

# Selectors Google has used for result snippets, newest first.
_SNIPPET_SELECTORS = (
    "div[data-sncf]",
    "div.VwiC3b",
    "span.aCOpRe",
    "div.IsZvec",
    "div.BNeawe.s3v9rd",
)

# Google's own navigation, account and cache links, as opposed to results that
# merely live on a Google property (e.g. developers.google.com).
_INTERNAL_HOST = re.compile(
    r"^((www|accounts|policies|maps|translate|webcache)\.)?google\.[a-z.]+$"
    r"|(^|\.)googleusercontent\.com$|(^|\.)gstatic\.com$"
)


def clean_url(href: str) -> Optional[str]:
    """Return the real target of a result link, or None if it is not one.

    Unwraps Google's ``/url?q=...`` redirects and drops internal links.
    """
    if not href:
        return None
    if href.startswith("/url?") or href.startswith("https://www.google.com/url?"):
        query = parse_qs(urlparse(href).query)
        href = (query.get("q") or query.get("url") or [""])[0]
    if not href.startswith(("http://", "https://")):
        return None
    host = urlparse(href).netloc.lower().split(":")[0]
    if _INTERNAL_HOST.search(host):
        return None
    return href


def _result_container(h3: Tag) -> Tag:
    """Walk up from a title to the element that holds the whole result."""
    node = h3
    for _ in range(8):
        parent = node.parent
        if parent is None or parent.name in ("body", "html", "[document]"):
            break
        node = parent
        classes = node.get("class") or []
        if "g" in classes or "Gx5Zad" in classes or node.has_attr("data-hveid"):
            return node
    return node


def _snippet(container: Tag, title: str) -> str:
    for selector in _SNIPPET_SELECTORS:
        found = container.select_one(selector)
        if found:
            text = found.get_text(" ", strip=True)
            if text and text != title:
                return text
    return ""


def _displayed_url(container: Tag) -> str:
    cite = container.find("cite")
    return cite.get_text("", strip=True) if cite else ""


def parse_results(html: str, start_position: int = 1) -> List[SearchResult]:
    """Parse organic search results out of a Google SERP."""
    soup = BeautifulSoup(html, "html.parser")
    results: List[SearchResult] = []
    seen = set()

    for h3 in soup.find_all("h3"):
        link = h3.find_parent("a", href=True) or h3.find("a", href=True)
        if link is None:
            container = _result_container(h3)
            link = container.find("a", href=True)
        if link is None:
            continue

        url = clean_url(link["href"])
        if not url or url in seen:
            continue

        title = h3.get_text(" ", strip=True)
        if not title:
            continue

        container = _result_container(h3)
        seen.add(url)
        results.append(
            SearchResult(
                position=start_position + len(results),
                title=title,
                url=url,
                snippet=_snippet(container, title),
                displayed_url=_displayed_url(container),
            )
        )

    return results


def detect_block(html: str) -> Optional[str]:
    """Return a reason if the page is a block/interstitial instead of results."""
    lowered = html.lower()
    if "unusual traffic from your computer network" in lowered or "/sorry/" in lowered:
        return "Google returned a CAPTCHA (unusual traffic detected)"
    if "enablejs" in lowered or "please click here if you are not redirected" in lowered:
        return "Google returned a JavaScript-required page"
    if "before you continue to google" in lowered or "consent.google" in lowered:
        return "Google returned a cookie-consent page"
    return None
