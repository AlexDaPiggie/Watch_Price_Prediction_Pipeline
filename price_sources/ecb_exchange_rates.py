"""Download daily exchange rates from the European Central Bank."""

import re

from database.exchange_rates import save_rates
from price_sources.polite_http import fetch

# the last 90 days, so rates for missed days are filled in too
URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"


def parse(xml):
    """Return (date, currency, units per euro) rows from the ECB file."""
    rows = []
    for date, block in re.findall(r"""<Cube time=['"]([\d-]+)['"]>(.*?)</Cube>""", xml, re.S):
        rows.append((date, "EUR", 1.0))
        rows += [
            (date, currency, float(rate))
            for currency, rate in re.findall(r"""currency=['"]([A-Z]{3})['"] rate=['"]([\d.]+)['"]""", block)
        ]
    return rows


def update(db, fetch=fetch):
    """Store the newest rates. Returns the latest date held."""
    rows = parse(fetch(URL)[0])
    if not rows:
        raise ValueError("no rates found in the ECB file")
    save_rates(db, rows)
    return max(row[0] for row in rows)
