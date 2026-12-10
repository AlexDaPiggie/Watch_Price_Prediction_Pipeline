"""Read every product from a dealer's public Shopify feed (/products.json)."""

import json

from price_sources.polite_http import Blocked, FetchError, allowed, fetch, parse_robots

PAGE_SIZE = 250
MAX_PAGES = 100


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
