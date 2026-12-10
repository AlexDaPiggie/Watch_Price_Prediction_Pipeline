import json

import pytest

from collection.collect_all_dealers import collect
from database import listings_db as database
from price_sources import polite_http, shopify_dealer_feed


def product(pid, available=True, price="1000.00"):
    return {
        "id": pid,
        "title": f"Watch {pid}",
        "body_html": "<p>Steel &amp; gold</p>",
        "variants": [{"available": available, "price": price, "sku": f"S{pid}"}],
        "published_at": "2026-01-01T00:00:00-05:00",
    }


@pytest.fixture
def db():
    return database.connect(":memory:")


def visit(db, day, products, complete=True):
    return database.record(db, "shop", f"2026-11-{day:02d}", products, complete)


def history(db, pid):
    return db.execute(
        "SELECT observed_at, previous_seen_at, status, price FROM states "
        "WHERE product_id=? ORDER BY run_id",
        (pid,),
    ).fetchall()


def test_only_changes_are_stored(db):
    visit(db, 1, [product(1)])
    visit(db, 2, [product(1)])
    assert history(db, 1) == [("2026-11-01", None, "available", 1000.0)]


def test_sale_is_bounded_by_previous_sighting(db):
    visit(db, 1, [product(1)])
    visit(db, 2, [product(1)])
    counts = visit(db, 5, [product(1, available=False)])
    assert counts["sold"] == 1
    assert history(db, 1)[-1] == ("2026-11-05", "2026-11-02", "unavailable", 1000.0)


def test_price_cut_is_a_change_but_not_a_sale(db):
    visit(db, 1, [product(1)])
    counts = visit(db, 2, [product(1, price="900.00")])
    assert (counts["changed"], counts["sold"]) == (1, 0)


def test_absent_listing_marked_missing_then_can_return(db):
    visit(db, 1, [product(1), product(2), product(3)])
    assert visit(db, 2, [product(1), product(2)])["missing"] == 1
    assert visit(db, 3, [product(1), product(2)])["missing"] == 0
    visit(db, 4, [product(1), product(2), product(3)])
    assert [row[2] for row in history(db, 3)] == ["available", "missing", "available"]


@pytest.mark.parametrize("complete, expected", [(False, "partial"), (True, "suspicious")])
def test_untrusted_visit_marks_nothing_missing(db, complete, expected):
    visit(db, 1, [product(i) for i in range(10)])
    counts = visit(db, 2, [product(1)], complete=complete)
    assert (counts["status"], counts["missing"]) == (expected, 0)


def test_lasting_shrink_is_accepted_on_the_second_visit(db):
    visit(db, 1, [product(i) for i in range(10)])
    visit(db, 2, [product(1)])
    counts = visit(db, 3, [product(1)])
    assert (counts["status"], counts["missing"]) == ("ok", 9)


def test_description_is_plain_text(db):
    visit(db, 1, [product(1)])
    assert db.execute("SELECT description FROM listings").fetchone()[0] == "Steel & gold"


def fake_site(pages, robots="", failing_page=None):
    def fetch(url):
        if url.endswith("robots.txt"):
            return robots, url
        if url.endswith("meta.json"):
            return '{"currency": "EUR"}', url
        page = int(url.rsplit("=", 1)[1])
        if page == failing_page:
            raise polite_http.FetchError("boom")
        return json.dumps({"products": pages[page - 1]}), url

    return fetch


def test_reads_all_pages(monkeypatch):
    monkeypatch.setattr(shopify_dealer_feed, "PAGE_SIZE", 2)
    site = fake_site([[product(1), product(2)], [product(3)]])
    products, complete, currency, _ = shopify_dealer_feed.read_catalog("shop", site)
    assert (len(products), complete, currency) == (3, True, "EUR")


def test_later_page_failure_is_incomplete(monkeypatch):
    monkeypatch.setattr(shopify_dealer_feed, "PAGE_SIZE", 2)
    site = fake_site([[product(1), product(2)]], failing_page=2)
    products, complete, _, _ = shopify_dealer_feed.read_catalog("shop", site)
    assert (len(products), complete) == (2, False)


def test_robots_disallow_is_obeyed(db):
    site = fake_site([[product(1)]], robots="User-agent: *\nDisallow: /products.json")
    assert collect(db, ["shop"], fetch=site, log=lambda line: None) is False
    assert db.execute("SELECT status, products FROM runs").fetchall() == [("blocked", 0)]
