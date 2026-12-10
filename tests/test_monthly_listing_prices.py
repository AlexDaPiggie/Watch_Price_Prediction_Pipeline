from database import exchange_rates, listings_db
from price_history.monthly_listing_prices import prices_by_listing_month
from watch_matching.watch_catalog import Listing


def listing(product_id, market="preowned", variants=1, store="shop.test"):
    return Listing(store, product_id, "t", None, f"https://{store}/{product_id}", "unavailable",
                   "2026-11-26T20:00:00+00:00", None, market, "unknown", variants)


def add(db, product_id, published, price, currency="USD", store="shop.test"):
    product = {"id": product_id, "title": "t", "published_at": published,
               "variants": [{"available": False, "price": price}]}
    listings_db.record(db, store, "2026-11-26T20:00:00+00:00", [product], False, currency)


def test_sold_listings_make_history_in_the_month_they_were_listed(tmp_path):
    path = tmp_path / "a.db"
    with listings_db.connect(path) as db:
        for i, (month, price) in enumerate([("2024-01", 100), ("2024-01", 200), ("2024-01", 300),
                                            ("2024-03", 400)]):
            add(db, i, f"{month}-15T10:00:00-05:00", price)
    [series] = prices_by_listing_month(path, [listing(i) for i in range(4)] + [listing(0, variants=2)])
    assert [(p["month"], p["median_usd"], p["listings"]) for p in series["months"]] == [
        ("2024-01", 200, 3), ("2024-03", 400, 1)]
    assert not series["trend_ready"]


def test_old_prices_use_the_rate_of_the_listing_date_and_are_skipped_without_one(tmp_path):
    path = tmp_path / "a.db"
    with listings_db.connect(path) as db:
        add(db, 1, "2020-05-04T10:00:00+00:00", 100, "EUR", "euro.test")
        add(db, 2, "2010-05-04T10:00:00+00:00", 100, "EUR", "euro.test")
        db.executescript(exchange_rates.SCHEMA)
        db.executemany("INSERT INTO fx_rates VALUES (?,?,?)",
                       [("2020-05-01", "USD", 1.1), ("2020-05-01", "EUR", 1)])
    [series] = prices_by_listing_month(path, [listing(1, store="euro.test"), listing(2, store="euro.test")])
    assert [(p["month"], p["median_usd"]) for p in series["months"]] == [("2020-05", 110.0)]


def test_a_dealer_bulk_upload_day_is_not_history(tmp_path):
    path = tmp_path / "a.db"
    with listings_db.connect(path) as db:
        for i in range(61):
            add(db, i, "2022-03-25T10:00:00+00:00", 100)
        add(db, 100, "2022-04-02T10:00:00+00:00", 200)
    [series] = prices_by_listing_month(path, [listing(0), listing(100)])
    assert [p["month"] for p in series["months"]] == ["2022-04"]
