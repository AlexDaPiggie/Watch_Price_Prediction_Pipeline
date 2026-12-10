"""Everything we know about one searched watch, put together for the API."""

from datetime import datetime, timezone

from price_history.current_asking_prices import current_asking_prices
from price_history.monthly_listing_prices import prices_by_listing_month


def search_with_prices(catalog, text, selected=None, now=None):
    """The search result, plus current prices when exactly one watch matched."""
    result = catalog.search(text, selected)
    found = result["watch"]
    result["prices"] = (current_asking_prices(catalog.watch_for(found), now or datetime.now(timezone.utc))
                        if found else [])
    return result


def listing_history(catalog, listings_db_path, brand, reference, dial=None):
    """Monthly prices by listing date. With no dial, all dials are mixed together."""
    listings = catalog.listings_of_reference(brand, reference, dial)
    return {"brand": brand, "reference": reference, "dial": dial, "dials_mixed": dial is None,
            "series": prices_by_listing_month(listings_db_path, listings)}
