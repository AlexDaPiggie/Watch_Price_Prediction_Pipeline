import json
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from api.watch_report import search_with_prices
from database import exchange_rates, listings_db
from database.price_archive import save_observations
from price_history.weekly_price_history import price_history, weekly_prices
from price_sources.common_crawl_archive import price_from_capture
from price_sources.csv_price_import import parse_price_row
from watch_matching.catalog_search import CatalogSearch
from watch_matching.watch_catalog import Listing, Watch, build_watch_catalog
from watch_matching.watch_identity import (
    WatchIdentity, dial_color_in_title, reference_in_description, reference_in_title,
)


def build_catalog(*paths):
    return CatalogSearch(build_watch_catalog(*paths))


def watch(ref, dial, status="available", variants=1):
    key = WatchIdentity("rolex", ref, dial)
    name = "Daytona" if ref == "126500LN" else "Oyster Perpetual"
    row = Listing("example.test", 1, f"{name} {dial} dial", f"https://example.test/{dial}.jpg",
                  f"https://example.test/{dial}", status, "2026-11-26T20:00:00+00:00",
                  17000, "preowned", "unknown", variants)
    return Watch(key, "Rolex", name, listings=[row])


def test_search_and_photo_require_exact_dial():
    watches = [watch("126500LN", "black"), watch("126500LN", "white"),
               watch("124300", "yellow"), watch("124300", "celebration", variants=2)]
    catalog = CatalogSearch({item.key: item for item in watches})
    assert catalog.search("Rolex Daytona 126500LN Panda")["image"]["url"].endswith("white.jpg")
    assert catalog.search("Rolex Daytona 126500LN black dial")["image"]["url"].endswith("black.jpg")
    ambiguous = catalog.search("Rolex 126500LN")
    assert ambiguous["match"] == "choose_variant"
    assert ambiguous["image"] is None
    celebration = catalog.search("Rolex 124300 Celebration blue dial")
    assert celebration["watch"]["dial"] == "celebration"
    assert celebration["image"] is None
    assert catalog.search("unrelated garbage")["neighbors"] == []


def test_photo_reused_across_conflicting_dials_is_withheld():
    black = watch("126500LN", "black")
    white = watch("126500LN", "white")
    white.listings[0] = replace(white.listings[0], image_url=black.listings[0].image_url + "?width=600")
    catalog = CatalogSearch({item.key: item for item in [black, white]})
    assert catalog.search("Rolex 126500LN Panda")["image"] is None
    assert catalog.search("Rolex 126500LN black dial")["image"] is None


def test_reference_and_dial_extraction_ignore_years_and_bracelet_colors():
    assert reference_in_title("2020 Rolex Ref. M124300-0002", "rolex", {"2020", "124300"}) == "124300"
    assert reference_in_title("2020 Rolex", "rolex", {"2020"}) is None
    assert reference_in_title("Omega Ref 012345 Ref 678910", "omega", set()) is None
    assert dial_color_in_title("Rolex blue dial and black bracelet", "Oyster Perpetual") == "blue"


def test_description_reference_needs_a_labelled_field():
    assert reference_in_description("Year: 1987 Case Reference: 16753 Dial: black", "rolex") == "16753"
    assert reference_in_description("The Daytona replaced reference 6263.", "rolex") is None
    assert reference_in_description("Reference: 1675 Bracelet reference: 7836", "rolex") == "1675"
    assert reference_in_description("Reference: N/A", "omega") is None
    assert reference_in_title("Omega Seamaster 300", "omega", {"300"}) is None


def test_catalog_works_with_collector_database_without_fx(tmp_path):
    seed = tmp_path / "seed.csv"
    seed.write_text("brand,model,ref\nRolex,Daytona,126500LN\nRolex,Oyster Perpetual,124300\n", encoding="utf-8")
    db_path = tmp_path / "collector.db"
    with listings_db.connect(db_path) as db:
        db.execute("CREATE TABLE enriched (store, product_id, is_watch, brand, model)")
        db.execute("INSERT INTO enriched VALUES ('example.test', 1, 1, 'Rolex', 'Daytona')")
        product = {"id": 1, "title": "126500LN black dial", "handle": "watch", "variants": [
            {"available": True, "price": "18000"}]}
        for day in ["2026-11-03", "2026-11-10"]:
            listings_db.record(db, "example.test", f"{day}T08:00:00+00:00", [product], True, "USD")
    catalog = build_catalog(db_path, seed)
    now = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)
    current = search_with_prices(catalog, "Rolex 126500LN black dial", now=now)
    assert current["prices"][0]["comparables"][0]["price_usd"] == 18000
    assert current["prices"][0]["range"] is None
    future = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    assert not search_with_prices(catalog, "Rolex 126500LN black dial", now=future)["prices"]
    selected = catalog.watches[WatchIdentity("rolex", "126500LN", "black")]
    rows = price_history(db_path, tmp_path / "archive.db", selected, now)
    assert [(row["week"], row["median"]) for row in rows[0]["weeks"]] == [
        ("2026-11-02", 18000), ("2026-11-09", 18000)]
    archive = tmp_path / "archive.db"
    save_observations(archive, [("auction", "https://example.test/lot", "2024-01-02", "rolex", "126500LN",
                                 "white", "Auction sold", "unknown", 19000, "USD")])
    catalog = build_catalog(db_path, seed, archive)
    result = search_with_prices(catalog, "Rolex Daytona 126500LN white dial", now=now)
    assert result["match"] == "exact" and result["prices"] == []
    archived_watch = catalog.watches[WatchIdentity("rolex", "126500LN", "white")]
    assert price_history(db_path, archive, archived_watch, now)[0]["weeks"][0]["median"] == 19000


def test_price_is_converted_at_latest_observation_even_when_price_did_not_change(tmp_path):
    seed = tmp_path / "seed.csv"
    seed.write_text("brand,model,ref\nRolex,Daytona,126500LN\nRolex,Oyster Perpetual,124300\n", encoding="utf-8")
    db_path = tmp_path / "collector.db"
    with listings_db.connect(db_path) as db:
        db.executescript(exchange_rates.SCHEMA)
        db.execute("CREATE TABLE enriched (store, product_id, is_watch, brand, model)")
        db.execute("INSERT INTO enriched VALUES ('example.test', 1, 1, 'Rolex', 'Daytona')")
        product = {"id": 1, "title": "126500LN black dial", "handle": "watch", "variants": [
            {"available": True, "price": "10000"}]}
        for day, rate in [("2026-11-03", 1.12), ("2026-11-10", 1.2)]:
            db.executemany("INSERT INTO fx_rates VALUES (?, ?, ?)", [(day, "USD", rate), (day, "EUR", 1)])
            listings_db.record(db, "example.test", f"{day}T08:00:00+00:00", [product], True, "EUR")
    catalog = build_catalog(db_path, seed)
    result = search_with_prices(catalog, "Rolex 126500LN black dial", now=datetime(2026, 11, 10, 9, tzinfo=timezone.utc))
    assert result["prices"][0]["comparables"][0]["price_usd"] == 12000


def test_archived_observation_is_validated_and_import_is_idempotent(tmp_path):
    row = {"brand": "Rolex", "reference": "M124300-0001", "dial": "Tiffany Blue", "source": "auction",
           "url": "https://example.test/lot", "price": "9300", "currency": "usd", "market": "Auction sold",
           "condition": "unknown", "captured_at": "2020-01-01"}
    parsed = parse_price_row(row)
    assert parsed[3:6] == ("rolex", "124300", "turquoise")
    assert save_observations(tmp_path / "archive.db", [parsed, parsed]) == 1
    assert save_observations(tmp_path / "archive.db", [parsed]) == 0
    with pytest.raises(ValueError):
        parse_price_row({**row, "price": "inf"})


def test_trend_gate_keeps_markets_and_currencies_separate():
    rows = [("archive", f"https://example.test/{i}", f"2026-11-{day:02}", "Dealer asking", "unknown", 5., currency)
            for day in (3, 10, 17) for i, currency in enumerate(("USD", "USD", "HKD"))]
    assert not any(group["trend_ready"] for group in weekly_prices(rows))
    rows += [("archive", "https://other.test/watch", f"2026-11-{day:02}", "Dealer asking", "unknown", 8., "USD")
             for day in (3, 10, 17)]
    assert {group["currency"]: group["trend_ready"] for group in weekly_prices(rows)} == {"USD": True, "HKD": False}


def test_archive_offer_must_match_dial_and_be_in_stock():
    data = {"@type": "Product", "brand": {"name": "Rolex"}, "name": "Rolex 124300 Yellow Dial",
            "offers": {"@type": "Offer", "availability": "https://schema.org/InStock", "price": 7000,
                       "priceCurrency": "USD"}}
    capture = {"timestamp": "20241001080101", "url": "https://example.test/lot"}

    def candidate(dial):
        html = f'<script type="application/ld+json">{json.dumps(data)}</script>'
        return price_from_capture(capture, html, "rolex", "124300", dial, "Oyster Perpetual", "Dealer asking")

    assert candidate("yellow")[-2:] == (7000, "USD")
    assert candidate("blue") is None
    data["offers"]["availability"] = "https://schema.org/OutOfStock"
    assert candidate("yellow") is None
