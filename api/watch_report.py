"""Everything we know about one searched watch, put together for the API."""

from datetime import datetime, timezone

from price_history.current_asking_prices import current_asking_prices


def search_with_prices(catalog, text, selected=None, now=None):
    """The search result, plus current prices when exactly one watch matched."""
    result = catalog.search(text, selected)
    found = result["watch"]
    result["prices"] = (current_asking_prices(catalog.watch_for(found), now or datetime.now(timezone.utc))
                        if found else [])
    return result
