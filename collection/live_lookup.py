"""Ask every dealer for one watch right now, and save what matches."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import config
from database import exchange_rates, listings_db
from price_sources import ecb_exchange_rates, shopify_dealer_search
from price_sources.polite_http import Blocked, FetchError
from watch_matching import is_watch_classifier
from watch_matching.brand_and_model_extractor import ALIASES
from watch_matching.text_normalization import normalize
from watch_matching.watch_identity import (
    normalize_brand, reference_in_description, reference_in_title,
)

# dealers that have not answered by then are left out, so the user is not kept waiting
DEADLINE_SECONDS = 35
# the same watch is not asked for again within this time
REMEMBER_SECONDS = 6 * 60 * 60

_one_at_a_time = threading.Lock()
_recent = {}


def is_same_watch(product, brand, reference):
    """Does this search result name exactly this brand and reference?"""
    title = product["title"] or ""
    description = listings_db.plain_text(product["body_html"])
    key = normalize_brand(brand)
    if f" {key} " not in f" {normalize(title)} {normalize(description)} ":
        return False
    named = (reference_in_title(title, key, {reference})
             or reference_in_description(description, key))
    return named == reference


@lru_cache(maxsize=1)
def _watch_classifier(db_path):
    db = listings_db.connect(db_path)
    try:
        rows = listings_db.all_listing_texts(db)
    finally:
        db.close()
    return is_watch_classifier.train([r[2] for r in rows], [r[4] for r in rows])


def only_watches(products, db_path):
    """Drop straps, boxes and other things that mention the reference."""
    if not products:
        return []
    flags = is_watch_classifier.predict(
        _watch_classifier(db_path), [p["title"] for p in products], [None] * len(products))
    return [product for product, is_watch in zip(products, flags) if is_watch]


def _ask_all(dealers, query, search):
    """({store: (products, currency)}, [stores that did not answer])."""
    pool = ThreadPoolExecutor(max_workers=len(dealers) or 1)
    asked = {pool.submit(search, store, query): store for store in dealers}
    done, _ = wait(asked, timeout=DEADLINE_SECONDS)
    pool.shutdown(wait=False, cancel_futures=True)
    answers, failed = {}, []
    for future, store in asked.items():
        try:
            if future not in done:
                raise FetchError("too slow")
            answers[store] = future.result()
        except (Blocked, FetchError, FileNotFoundError, OSError):
            failed.append(store)
    return answers, failed


def look_up(brand, reference, db_path=None, dealers=None,
            search=shopify_dealer_search.search, keep_watches=only_watches,
            update_rates=ecb_exchange_rates.update):
    """Search all dealers for `reference` and save the matching listings.

    Returns {"checked_at", "dealers_asked", "dealers_failed", "listings_found"}.
    """
    db_path = db_path or config.LISTINGS_DB_PATH
    dealers = config.DEALER_WEBSITES if dealers is None else dealers
    watch = (str(db_path), normalize_brand(brand), reference)
    with _one_at_a_time:
        remembered = _recent.get(watch)
        if remembered and time.monotonic() - remembered[0] < REMEMBER_SECONDS:
            return remembered[1]
        name = ALIASES.get(normalize(brand), brand)
        answers, failed = _ask_all(dealers, f"{name} {reference}", search)
        now = datetime.now(timezone.utc)
        found = 0
        db = listings_db.connect(db_path)
        try:
            for store, (products, currency) in answers.items():
                matches = keep_watches(
                    [p for p in products if is_same_watch(p, brand, reference)], db_path)
                if matches:
                    found += listings_db.record_search_results(
                        db, store, now.isoformat(timespec="seconds"), matches, currency, name)
                    if currency != "USD":
                        _refresh_rates(db, now, update_rates)
        finally:
            db.close()
        result = {"checked_at": now.isoformat(timespec="seconds"), "dealers_asked": len(dealers),
                  "dealers_failed": sorted(failed), "listings_found": found}
        # if nobody answered, let the next search try again
        if answers:
            _recent[watch] = (time.monotonic(), result)
        return result


def _refresh_rates(db, now, update_rates):
    """Prices in other currencies need an exchange rate from the last few days."""
    latest = exchange_rates.latest_date(db)
    if latest and latest >= (now - timedelta(days=4)).date().isoformat():
        return
    try:
        update_rates(db)
    except (Blocked, FetchError, FileNotFoundError, ValueError):
        pass  # those prices show up after the next successful update
