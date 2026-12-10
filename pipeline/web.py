"""Polite fetching of public Shopify product feeds.

robots.txt is obeyed. A refusal (401/403) ends the visit; it is never worked around.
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
PAGE_SIZE = 250
MAX_PAGES = 100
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
    """Return (body text, final url). Retries rate limits and server errors."""
    for attempt in range(1, RETRIES + 1):
        time.sleep(DELAY_SECONDS)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60, context=TLS) as response:
                return response.read(MAX_BYTES).decode("utf-8", "replace"), response.geturl()
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise Blocked(f"HTTP {error.code} for {url}") from error
            if error.code == 404:
                raise FileNotFoundError(url) from error
            problem = f"HTTP {error.code}"
        except OSError as error:
            problem = str(error)
        if attempt < RETRIES:
            time.sleep(15 * attempt)
    raise FetchError(f"{problem} for {url}")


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


def read_catalog(store, fetch=fetch):
    """Return (products, complete, currency, note) for one store.

    complete is False when a later page failed, so absent products prove nothing.
    """
    try:
        robots, final = fetch(f"https://{store}/robots.txt")
        host = final.split("/")[2]
        rules = parse_robots(robots)
    except FileNotFoundError:
        host, rules = store, []

    products, note = {}, ""
    complete = False
    for page in range(1, MAX_PAGES + 1):
        url = f"https://{host}/products.json?limit={PAGE_SIZE}&page={page}"
        if not allowed(rules, url):
            note = f"robots.txt disallows page {page}"
            if page == 1:
                raise Blocked(note)
            break
        try:
            batch = json.loads(fetch(url)[0])["products"]
        except (Blocked, FetchError, FileNotFoundError, ValueError, KeyError) as error:
            if page == 1:
                raise
            note = f"stopped at page {page}: {error}"
            break
        # the feed can shift between pages, so keep one copy per id
        products.update({p["id"]: p for p in batch})
        if len(batch) < PAGE_SIZE:
            complete = True
            break
    else:
        note = f"more than {MAX_PAGES} pages"

    currency = None
    if allowed(rules, f"https://{host}/meta.json"):
        try:
            currency = json.loads(fetch(f"https://{host}/meta.json")[0]).get("currency")
        except (Blocked, FetchError, FileNotFoundError, ValueError):
            pass
    return list(products.values()), complete, currency, note
