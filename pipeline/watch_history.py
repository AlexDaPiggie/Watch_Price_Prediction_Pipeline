"""Dated and attributable watch price observations for the map."""

import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from pipeline.watchmap import MARKET_NAMES, secure_url


SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    source TEXT NOT NULL, url TEXT NOT NULL, captured_at TEXT NOT NULL,
    brand TEXT NOT NULL, reference TEXT NOT NULL, dial TEXT NOT NULL,
    market TEXT NOT NULL, condition TEXT NOT NULL,
    price REAL NOT NULL, currency TEXT NOT NULL,
    PRIMARY KEY (source, url, captured_at)
);
CREATE INDEX IF NOT EXISTS observations_watch ON observations(brand, reference, dial);
"""


def save_observations(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        with db:
            db.executemany("INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?,?,?,?)", records)
        return db.total_changes


def archived_rows(path, key):
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("""
            SELECT source, url, captured_at, market, condition, price, currency FROM observations
            WHERE brand=? AND reference=? AND dial=?
        """, (key.brand, key.reference, key.dial)).fetchall()


def daily_rows(path, watch, since):
    sql = """
        SELECT r.observed_at, s.price, COALESCE(sr.currency, r.currency)
        FROM runs r JOIN states s ON s.store=r.store AND s.product_id=?
            AND s.run_id=(SELECT MAX(x.run_id) FROM states x
                          WHERE x.store=r.store AND x.product_id=? AND x.run_id<=r.id)
        JOIN runs sr ON sr.id=s.run_id
        WHERE r.store=? AND r.status='ok' AND r.observed_at BETWEEN ? AND ?
            AND s.status='available' AND s.price>0
    """
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for listing in watch.listings:
            if listing.variants != 1:
                continue
            for checked, price, currency in db.execute(sql, (listing.product_id, listing.product_id,
                                                            listing.store, since, listing.checked_at)):
                yield ("Daily dealer collection", listing.url, checked, listing.market,
                       listing.condition, price, currency)


def weekly_prices(records):
    # Keep one price per listing per day, then summarize across distinct listings.
    daily = {}
    for source, url, stamp, market, condition, price, currency in records:
        if not currency or not secure_url(url) or not math.isfinite(price) or price <= 0:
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


def history(collector_path: Path, archive_path: Path, watch, now=None):
    if not watch.key.dial:
        return []
    since = (now or datetime.now(timezone.utc)) - timedelta(days=180)
    records = archived_rows(archive_path, watch.key)
    records.extend(daily_rows(collector_path, watch, since.isoformat()))
    return weekly_prices(records)
