"""What dealers are asking for a watch right now."""

from collections import defaultdict
from datetime import datetime, timedelta

import numpy as np

from price_history.market_names import MARKET_NAMES

# a listing counts as current only if it was seen this recently
MAX_AGE = timedelta(days=35)  # collection is about monthly, plus a few days' slack
MIN_LISTINGS_FOR_RANGE = 3


def seen_recently(listing, now):
    checked = datetime.fromisoformat(listing.checked_at)
    return timedelta() <= now - checked <= MAX_AGE


def current_asking_prices(listings, now):
    """One group per market and condition, with a middle-half price range if there is enough data."""
    grouped = defaultdict(list)
    for row in listings:
        if (row.variants == 1 and row.status == "available" and row.price_usd and row.price_usd > 0
                and seen_recently(row, now)):
            grouped[row.market, row.condition].append(row)
    results = []
    for (market, condition), rows in sorted(grouped.items()):
        prices = [row.price_usd for row in rows]
        enough = (market != "unknown" and len(rows) >= MIN_LISTINGS_FOR_RANGE
                  and len({row.store for row in rows}) >= 2)
        bounds = np.quantile(prices, [.25, .75]).tolist() if enough else None
        results.append({"market": MARKET_NAMES[market], "condition": condition, "range": bounds,
                        "count": len(rows), "comparables": [
                            {"title": row.title, "url": row.url, "price_usd": row.price_usd,
                             "checked_at": row.checked_at} for row in rows[:30]]})
    return results
