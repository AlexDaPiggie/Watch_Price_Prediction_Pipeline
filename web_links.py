"""Checks on links that came from outside websites."""

from urllib.parse import urlsplit


def https_url_or_none(url):
    """The url if it is a plain HTTPS link that is safe to show, else None."""
    try:
        parsed = urlsplit(url or "")
    except ValueError:
        return None
    return url if parsed.scheme == "https" and parsed.hostname and not parsed.username else None
