"""Add historical prices from a hand-checked CSV file to the price archive.

Usage: python -m price_sources.csv_price_import prices.csv
"""

import argparse
import csv
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path

import config
from database.price_archive import save_observations
from watch_matching.watch_identity import DIALS, normalize_brand, normalize_reference
from web_links import https_url_or_none

MARKETS = {"Auction sold", "Dealer asking", "Retail asking"}


def parse_price_row(row):
    """Validate one row. Returns a tuple ready for the price archive."""
    brand = normalize_brand(row["brand"])
    reference = normalize_reference(row["reference"], brand)
    dial = row["dial"].strip().lower()
    dial = DIALS.get(dial, dial)
    source, url = row["source"].strip(), https_url_or_none(row["url"].strip())
    price, currency = float(row["price"]), row["currency"].strip().upper()
    market, condition = row["market"].strip(), row["condition"].strip().lower()
    value = row["captured_at"].strip()
    if len(value) == 10:
        captured = date.fromisoformat(value).isoformat()
    else:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            raise ValueError("observation timestamps must include a timezone")
        captured = moment.astimezone(timezone.utc).isoformat(timespec="seconds")
    if date.fromisoformat(captured[:10]) > datetime.now(timezone.utc).date():
        raise ValueError("observation date is in the future")
    if not all((source, url, brand, reference, condition)) or market not in MARKETS:
        raise ValueError("missing identity or provenance, or unknown market")
    if dial not in {*DIALS.values(), "celebration"} or not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("unrecognized dial or currency")
    if not math.isfinite(price) or price <= 0:
        raise ValueError("price must be finite and positive")
    return source, url, captured, brand, reference, dial, market, condition, price, currency


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--database", type=Path, default=config.PRICE_ARCHIVE_DB_PATH)
    args = parser.parse_args()
    records = []
    with args.csv.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            try:
                records.append(parse_price_row(row))
            except (KeyError, AttributeError, ValueError) as error:
                parser.error(f"line {reader.line_num}: {error}")
    print(f"{save_observations(args.database, records)} new observations from {len(records)} input rows")


if __name__ == "__main__":
    main()
