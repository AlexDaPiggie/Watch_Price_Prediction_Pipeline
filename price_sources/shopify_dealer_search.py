"""Ask one dealer's official product search for a watch (Shopify's /api/ucp/mcp).

Results are returned in the same shape as the dealer's product feed, so they can
be saved the same way. The search gives no listing date.
"""

import json

import config
from price_sources.polite_http import Blocked, FetchError, allowed, fetch_once, parse_robots, post_json

RESULTS = 50


def search(store, query, fetch=fetch_once, post=post_json):
    """Return (products, currency) for one store."""
    try:
        robots, final = fetch(f"https://{store}/robots.txt")
        host, rules = _same_site(store, final.split("/")[2]), parse_robots(robots)
    except FileNotFoundError:
        host, rules = store, []
    url = f"https://{host}/api/ucp/mcp"
    if not allowed(rules, url):
        raise Blocked(f"robots.txt disallows {url}")
    reply = post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "search_catalog", "arguments": {
            "meta": {"ucp-agent": {"profile": config.DEALER_SEARCH_PROFILE_URL}},
            "catalog": {"query": query, "pagination": {"limit": RESULTS}}}}})
    try:
        found = json.loads(reply["result"]["content"][0]["text"])["products"]
        currencies = {p["price_range"]["min"]["currency"] for p in found}
        if len(currencies) > 1:
            raise FetchError(f"mixed currencies from {url}")
        return [_as_feed_product(p) for p in found], next(iter(currencies), None)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise FetchError(f"unexpected reply from {url}: {str(reply)[:200]}") from error


def _same_site(store, redirected):
    """Follow a dealer between www and bare domain, never to another site."""
    return redirected if redirected.removeprefix("www.") == store.removeprefix("www.") else store


def _as_feed_product(product):
    return {
        "id": int(product["id"].rsplit("/", 1)[1]),
        "handle": product.get("handle"),
        "title": product.get("title"),
        "tags": product.get("tags") or [],
        "body_html": (product.get("description") or {}).get("html"),
        "images": [{"src": item["url"]} for item in product.get("media") or [] if item.get("url")],
        "variants": [{
            # the search gives prices in cents
            "price": variant["price"]["amount"] / 100,
            "available": (variant.get("availability") or {}).get("available", False),
            "sku": variant.get("sku"),
        } for variant in product.get("variants") or []],
    }
