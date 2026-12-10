"""Price history from listing dates: what was asked for watches listed in each month.

A dealer feed keeps old listings, sold ones included, with the date each was listed
and its last asking price. That reaches back years before our own collection began.
It is not a sale price, and the price may have been changed after the listing date.

A dealer moving to a new website stamps its whole back catalog with the day of the
move. Those dates are false, so days with too many listings are left out.
"""

from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from database.listings_db import connect_read_only, days_with_more_listings_than, price_and_listing_date
from price_history.market_names import MARKET_NAMES

# a trend needs this many months that each have this many listings
TREND_MONTHS = 3
TREND_LISTINGS_PER_MONTH = 3
# more than this from one dealer in one day is a bulk upload, not new stock
BULK_UPLOAD_PER_DAY = 60
# dealers put $1 and the like on items without a real price
PLACEHOLDER_PRICE_BELOW_USD = 50


def prices_by_listing_month(listings_db_path: Path, listings):
    """One series per market, oldest month first."""
    by_market = defaultdict(lambda: defaultdict(list))
    with closing(connect_read_only(listings_db_path)) as db:
        bulk_days = days_with_more_listings_than(db, BULK_UPLOAD_PER_DAY)
        for listing in listings:
            if listing.variants != 1:
                continue
            found = price_and_listing_date(db, listing.store, listing.product_id)
            if (found and found[1] >= PLACEHOLDER_PRICE_BELOW_USD
                    and (listing.store, found[0][:10]) not in bulk_days):
                listed_at, price_usd = found
                by_market[listing.market][listed_at[:7]].append((price_usd, listing.url))
    return [_series(market, months) for market, months in sorted(by_market.items())]


def _series(market, months):
    points = []
    for month, entries in sorted(months.items()):
        low, middle, high = np.quantile([price for price, _ in entries], [.25, .5, .75])
        points.append({"month": month, "median_usd": round(float(middle), 2),
                       "low_usd": round(float(low), 2), "high_usd": round(float(high), 2),
                       "listings": len(entries), "sources": [url for _, url in entries[:8]]})
    solid = sum(point["listings"] >= TREND_LISTINGS_PER_MONTH for point in points)
    return {"market": MARKET_NAMES[market], "listings": sum(point["listings"] for point in points),
            "months": points, "trend_ready": market != "unknown" and solid >= TREND_MONTHS}
