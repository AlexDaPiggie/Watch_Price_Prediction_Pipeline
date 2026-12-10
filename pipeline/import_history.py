"""Import an audited CSV of historical prices into the local Watch Map archive."""

import argparse
import csv
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path

from pipeline.identity import DIALS, reference_key
from pipeline.watch_history import save_observations
from pipeline.watchmap import brand_key, secure_url


ARCHIVE_PATH = Path(__file__).resolve().parents[1] / "data" / "history" / "observations.db"
MARKETS = {"Auction sold", "Dealer asking", "Retail asking"}


def observation(row):
    brand = brand_key(row["brand"])
    reference = reference_key(row["reference"], brand)
    dial = row["dial"].strip().lower()
    dial = DIALS.get(dial, dial)
    source, url = row["source"].strip(), secure_url(row["url"].strip())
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
    parser.add_argument("--database", type=Path, default=ARCHIVE_PATH)
    args = parser.parse_args()
    records = []
    with args.csv.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            try:
                records.append(observation(row))
            except (KeyError, AttributeError, ValueError) as error:
                parser.error(f"line {reader.line_num}: {error}")
    print(f"{save_observations(args.database, records)} new observations from {len(records)} input rows")


if __name__ == "__main__":
    main()
