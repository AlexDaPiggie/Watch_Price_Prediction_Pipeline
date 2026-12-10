"""The web API. Run with: python -m uvicorn api.server:app"""

import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import config
from api.watch_report import listing_history, needs_live_lookup, search_with_prices
from collection.live_lookup import look_up
from price_history.weekly_price_history import price_history
from watch_matching.catalog_search import CatalogSearch
from watch_matching.watch_catalog import build_watch_catalog
from watch_matching.watch_identity import WatchIdentity, normalize_brand, normalize_reference

SEARCH_PAGE = Path(__file__).with_name("search_page.html")
app = FastAPI(title="Watch Prices", version="0.1.0")


@lru_cache(maxsize=1)
def _load_catalog(*file_versions):
    # file_versions only makes the cache reload when a data file changes
    return CatalogSearch(build_watch_catalog(
        config.LISTINGS_DB_PATH, config.REFERENCE_WATCHES_CSV, config.PRICE_ARCHIVE_DB_PATH))


def catalog():
    try:
        archive = config.PRICE_ARCHIVE_DB_PATH
        return _load_catalog(config.LISTINGS_DB_PATH.stat().st_mtime_ns,
                             config.REFERENCE_WATCHES_CSV.stat().st_mtime_ns,
                             archive.stat().st_mtime_ns if archive.is_file() else None)
    except (FileNotFoundError, sqlite3.Error, ValueError) as error:
        raise HTTPException(503, "The server needs a labelled listings database and the reference watches CSV.") from error


class WatchCard(BaseModel):
    brand: str = Field(max_length=100)
    reference: str = Field(max_length=60)
    dial: str = Field(default="", max_length=60)


@app.get("/", include_in_schema=False)
def search_page():
    return FileResponse(SEARCH_PAGE)


@app.get("/v1/search")
def search(q: str = Query(min_length=2, max_length=250)):
    return search_with_prices(catalog(), q)


@app.get("/v1/listing-history")
def history_by_listing_date(brand: str = Query(max_length=100), reference: str = Query(max_length=60),
                            dial: str | None = Query(default=None, max_length=60)):
    """Monthly asking prices by listing date. Leave dial out to combine all dials."""
    return listing_history(catalog(), config.LISTINGS_DB_PATH, brand, reference, dial)


@app.post("/v1/appraisals")
def appraise(card: WatchCard):
    """Current prices and price history for an exact brand, reference and dial.

    If we have nothing recent for the reference, every dealer is asked first,
    which can take up to a minute.
    """
    found_catalog = catalog()
    live = None
    if needs_live_lookup(found_catalog, card.brand, card.reference, datetime.now(timezone.utc)):
        brand = normalize_brand(card.brand)
        live = look_up(found_catalog.brand_names[brand], normalize_reference(card.reference, brand))
        found_catalog = catalog()
    result = search_with_prices(found_catalog, f"{card.brand} {card.reference} {card.dial} dial",
                                selected=WatchIdentity(card.brand, card.reference, card.dial))
    result["history"] = (price_history(config.LISTINGS_DB_PATH, config.PRICE_ARCHIVE_DB_PATH,
                                       found_catalog.watch_for(result["watch"]))
                         if result["watch"] else [])
    found = result["watch"]
    result["listing_history"] = (listing_history(found_catalog, config.LISTINGS_DB_PATH, found["brand"],
                                                 found["reference"], found["dial"] or None)
                                 if found else None)
    result["live_lookup"] = live
    return result
