"""Collect Google search results via HTML scraping, SerpApi or the Custom Search JSON API."""

from .api import CustomSearchClient
from .browser import BrowserScraper
from .errors import BlockedError, GoogleScraperError
from .models import SearchResult
from .parser import parse_results
from .scraper import GoogleScraper
from .serpapi import SerpApiClient

__all__ = [
    "BlockedError",
    "BrowserScraper",
    "CustomSearchClient",
    "GoogleScraper",
    "GoogleScraperError",
    "SearchResult",
    "SerpApiClient",
    "parse_results",
]

__version__ = "0.1.0"
