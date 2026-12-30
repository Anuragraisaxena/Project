class GoogleScraperError(Exception):
    """Base error for the package."""


class BlockedError(GoogleScraperError):
    """Google answered with a CAPTCHA, a rate-limit, or a JavaScript-only page."""
