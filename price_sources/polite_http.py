"""Polite web requests: wait between calls and obey robots.txt.

A refusal (401/403) ends the visit; it is never worked around.
"""

import json
import re
import ssl
import time
import urllib.error
import urllib.request

import certifi

USER_AGENT = "watch-sellthrough-research/0.1"
DELAY_SECONDS = 2
MAX_BYTES = 40_000_000
RETRIES = 3


# Python on Windows cannot complete some certificate chains from the system store
# alone, so the Mozilla bundle is added. Certificates are always verified.
TLS = ssl.create_default_context()
TLS.load_verify_locations(certifi.where())


class Blocked(Exception):
    """The site refuses automated access."""


class FetchError(Exception):
    """The page could not be read."""


def fetch(url):
    """Return (body text, final url)."""
    body, final_url = _download(url)
    return body.decode("utf-8", "replace"), final_url


def fetch_bytes(url):
    """The body as it is, for files that are not text."""
    return _download(url)[0]


def fetch_once(url):
    """Like fetch, but one quick try: for when someone is waiting for the answer."""
    body, final_url = _download(url, tries=1, delay=0, timeout=10)
    return body.decode("utf-8", "replace"), final_url


def _download(url, tries=RETRIES, delay=DELAY_SECONDS, timeout=60):
    """Return (body, final url). Retries rate limits and server errors."""
    for attempt in range(1, tries + 1):
        time.sleep(delay)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=TLS) as response:
                return response.read(MAX_BYTES), response.geturl()
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise Blocked(f"HTTP {error.code} for {url}") from error
            if error.code == 404:
                raise FileNotFoundError(url) from error
            problem = f"HTTP {error.code}"
        except OSError as error:
            problem = str(error)
        if attempt < tries:
            time.sleep(15 * attempt)
    raise FetchError(f"{problem} for {url}")


def post_json(url, payload):
    """Send JSON, return the JSON reply. No retries: someone is waiting for the answer."""
    request = urllib.request.Request(url, json.dumps(payload).encode(), {
        "User-Agent": USER_AGENT, "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(request, timeout=15, context=TLS) as response:
            return json.loads(response.read(MAX_BYTES))
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Blocked(f"HTTP {error.code} for {url}") from error
        raise FetchError(f"HTTP {error.code} for {url}") from error
    except (OSError, ValueError) as error:
        raise FetchError(f"{error} for {url}") from error


def parse_robots(text):
    """Rules for the '*' agent as (allow, pattern) pairs."""
    rules, agents, in_rules = [], [], False
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value)
        elif key in ("allow", "disallow"):
            in_rules = True
            if "*" in agents and value:
                rules.append((key == "allow", value))
    return rules


def allowed(rules, url):
    """Longest matching rule wins; Allow wins ties. Supports * and $."""
    path = re.sub(r"^https?://[^/]+", "", url) or "/"
    best = (0, True)
    for is_allow, pattern in rules:
        regex = re.escape(pattern).replace(r"\*", ".*")
        if regex.endswith(r"\$"):
            regex = regex[:-2] + "$"
        if re.match(regex, path):
            best = max(best, (len(pattern), is_allow))
    return best[1]
