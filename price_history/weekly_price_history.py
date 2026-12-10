"""How a watch's asking price moved week by week."""

import math
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from database.listings_db import available_prices_per_visit, connect_read_only
from database.price_archive import observations_for_watch
from price_history.market_names import MARKET_NAMES
from web_links import https_url_or_none

LOOKBACK = timedelta(days=180)


def dealer_records(listings_db_path, watch, since):
    """Prices of this watch's listings as seen on each collection visit."""
    with closing(connect_read_only(listings_db_path)) as db:
        for listing in watch.listings:
            if listing.variants != 1:
                continue
            for checked, price, currency in available_prices_per_visit(
                    db, listing.store, listing.product_id, since, listing.checked_at):
                yield ("Daily dealer collection", listing.url, checked, listing.market,
                       listing.condition, price, currency)


def weekly_prices(records):
    # Keep one price per listing per day, then summarize across distinct listings.
    daily = {}
    for source, url, stamp, market, condition, price, currency in records:
        if not currency or not https_url_or_none(url) or not math.isfinite(price) or price <= 0:
            continue
        day = date.fromisoformat(stamp[:10])
        week = day - timedelta(days=day.weekday())
        key = (source, market, condition, currency, week.isoformat(), url, day.isoformat())
        if key not in daily or stamp > daily[key][0]:
            daily[key] = (stamp, price)
    listings = defaultdict(list)
    for (*group, url, _day), (_, price) in daily.items():
        listings[(*group, url)].append(price)
    weeks = defaultdict(dict)
    for (*group, url), prices in listings.items():
        weeks[tuple(group)][url] = median(prices)
    series = defaultdict(list)
    for (*group, week), values in sorted(weeks.items()):
        series[tuple(group)].append({"week": week, "median": median(values.values()),
                                     "listings": len(values), "sources": list(sorted(values))[:8]})
    return [{"source": source, "market": MARKET_NAMES.get(market, market), "condition": condition,
             "currency": currency, "weeks": weeks,
             "trend_ready": market != "unknown" and sum(w["listings"] >= 3 for w in weeks) >= 3}
            for (source, market, condition, currency), weeks in series.items()]


def price_history(listings_db_path: Path, archive_db_path: Path, watch, now=None):
    """Weekly series from the archive and our own visits. Empty when the dial is unknown."""
    if not watch.key.dial:
        return []
    since = (now or datetime.now(timezone.utc)) - LOOKBACK
    records = observations_for_watch(archive_db_path, watch.key.brand, watch.key.reference, watch.key.dial)
    records.extend(dealer_records(listings_db_path, watch, since.isoformat()))
    return weekly_prices(records)
