"""Everything we know about one searched watch, put together for the API."""

from datetime import datetime, timezone

from price_history.current_asking_prices import current_asking_prices, seen_recently
from price_history.monthly_listing_prices import prices_by_listing_month
from watch_matching.watch_identity import normalize_brand, normalize_reference


def search_with_prices(catalog, text, selected=None, now=None):
    """The search result, plus current prices.

    With no dial chosen, prices of all dials of the reference are combined.
    """
    result = catalog.search(text, selected)
    found, asked = result["watch"], result["asked"]
    if found:
        listings = catalog.watch_for(found).listings
    elif asked and not (selected and selected.dial):
        listings = catalog.listings_of_reference(asked["brand"], asked["reference"])
    else:
        listings = []
    result["prices"] = current_asking_prices(listings, now or datetime.now(timezone.utc))
    result["prices_dials_mixed"] = not found and bool(result["prices"])
    return result


def needs_live_lookup(catalog, brand, reference, now):
    """True when no listing of this reference was checked recently.

    Only for brands we already know: what a lookup finds is saved under the brand.
    """
    key = normalize_brand(brand)
    if key not in catalog.brand_names or not normalize_reference(reference, key):
        return False
    return not any(seen_recently(row, now) for row in catalog.listings_of_reference(brand, reference))


def listing_history(catalog, listings_db_path, brand, reference, dial=None):
    """Monthly prices by listing date. With no dial, all dials are mixed together."""
    listings = catalog.listings_of_reference(brand, reference, dial)
    return {"brand": brand, "reference": reference, "dial": dial, "dials_mixed": dial is None,
            "series": prices_by_listing_month(listings_db_path, listings)}
