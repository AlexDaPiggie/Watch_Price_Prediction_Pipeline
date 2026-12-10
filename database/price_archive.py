"""The price archive database: dated prices from web archives and imported files."""

import sqlite3
from contextlib import closing

from database.listings_db import connect_read_only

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
    """records: tuples in the column order above. Returns how many were new."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        with db:
            db.executemany("INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?,?,?,?)", records)
        return db.total_changes


def observations_for_watch(path, brand, reference, dial):
    """(source, url, captured_at, market, condition, price, currency) for one watch."""
    if not path.is_file():
        return []
    with closing(connect_read_only(path)) as db:
        return db.execute("""
            SELECT source, url, captured_at, market, condition, price, currency FROM observations
            WHERE brand=? AND reference=? AND dial=?
        """, (brand, reference, dial)).fetchall()


def watches_in_archive(path):
    """Distinct (brand, reference, dial) that have at least one archived price."""
    if not path or not path.is_file():
        return []
    with closing(connect_read_only(path)) as db:
        return db.execute("SELECT DISTINCT brand, reference, dial FROM observations").fetchall()
