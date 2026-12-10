import json

import pytest

from collection import live_lookup
from database import listings_db
from price_sources import shopify_dealer_search
from price_sources.polite_http import Blocked, FetchError
from watch_matching.watch_identity import reference_in_query


def search_reply(*products):
    return {"result": {"content": [{"type": "text", "text": json.dumps({"products": list(products)})}]}}


def search_product(number=7, title="Rolex Submariner Ref. 16610", cents=950000, available=True):
    return {"id": f"gid://shopify/Product/{number}", "handle": f"watch-{number}", "title": title,
            "description": {"html": "<p>Steel.</p>"},
            "price_range": {"min": {"amount": cents, "currency": "USD"}},
            "variants": [{"price": {"amount": cents, "currency": "USD"},
                          "availability": {"available": available}}]}


def feed_product(**changes):
    return shopify_dealer_search.search(
        "shop.test", "q", fetch=lambda url: ("", url),
        post=lambda url, payload: search_reply(search_product(**changes)))[0][0]


def test_search_converts_cents_and_obeys_robots():
    product = feed_product()
    assert (product["id"], product["variants"][0]["price"]) == (7, 9500)
    with pytest.raises(Blocked):
        shopify_dealer_search.search(
            "shop.test", "q", fetch=lambda url: ("User-agent: *\nDisallow: /api/", url),
            post=lambda url, payload: pytest.fail("asked although refused"))


def test_only_the_exact_brand_and_reference_match():
    same = live_lookup.is_same_watch
    assert same(feed_product(), "Rolex", "16610")
    assert not same(feed_product(title="Rolex Submariner Ref. 16613"), "Rolex", "16610")
    assert not same(feed_product(title="Omega Ref. 16610"), "Rolex", "16610")


def look_up(db_path, search, dealers):
    return live_lookup.look_up("Rolex", "16610", db_path, dealers, search=search,
                               keep_watches=lambda products, path: products)


def test_lookup_saves_matches_and_reports_dealers_that_failed(tmp_path):
    db_path = tmp_path / "listings.db"

    def search(store, query):
        if store == "down.test":
            raise FetchError("down")
        return [feed_product(), feed_product(number=8, title="Rolex strap")], "USD"

    result = look_up(db_path, search, ["shop.test", "down.test"])
    assert (result["listings_found"], result["dealers_failed"]) == (1, ["down.test"])
    saved = listings_db.latest_watch_listings(db_path)
    assert [(row["product_id"], row["price_usd"]) for row in saved] == [(7, 9500)]


def test_search_keeps_what_the_full_feed_knew(tmp_path):
    db = listings_db.connect(tmp_path / "listings.db")
    full = {**feed_product(), "published_at": "2024-01-05T00:00:00Z", "vendor": "Rolex"}
    listings_db.record(db, "shop.test", "2026-01-01T00:00:00+00:00", [full], True, "USD")
    sold = feed_product(available=False)
    listings_db.record_search_results(db, "shop.test", "2026-02-01T00:00:00+00:00", [sold], "USD", "Rolex")
    assert db.execute("SELECT published_at, vendor, last_seen FROM listings").fetchall() == [
        ("2024-01-05T00:00:00Z", "Rolex", "2026-02-01T00:00:00+00:00")]
    assert db.execute("SELECT status, previous_seen_at FROM states ORDER BY run_id DESC").fetchone() == (
        "unavailable", "2026-01-01T00:00:00+00:00")
    db.close()


def test_search_never_follows_a_redirect_to_another_site():
    asked = []

    def post(url, payload):
        asked.append(url)
        return search_reply()

    for redirected in ("https://www.shop.test/robots.txt", "https://127.0.0.1/robots.txt"):
        shopify_dealer_search.search("shop.test", "q", fetch=lambda url: ("", redirected), post=post)
    assert asked == ["https://www.shop.test/api/ucp/mcp", "https://shop.test/api/ucp/mcp"]


def test_lookups_are_limited_per_hour(tmp_path, monkeypatch):
    monkeypatch.setattr(live_lookup, "MAX_LOOKUPS_PER_HOUR", 0)
    assert look_up(tmp_path / "listings.db", lambda store, query: pytest.fail("asked"), ["shop.test"]) is None


def test_unknown_reference_is_read_from_typed_text():
    assert reference_in_query("Omega 145.022 from 1969", "omega") == "145.022"
    assert reference_in_query("Omega Speedmaster 1969", "omega") is None
