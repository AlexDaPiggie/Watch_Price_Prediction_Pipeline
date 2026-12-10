"""Download daily exchange rates from the European Central Bank."""

import io
import zipfile

from database.exchange_rates import save_rates
from price_sources.polite_http import fetch_bytes

# every day since 1999: listing dates go back years, so old rates are needed too
URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"


def parse(archive):
    """Return (date, currency, units per euro) rows from the zipped ECB table."""
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        lines = files.read(files.namelist()[0]).decode("utf-8").splitlines()
    currencies = lines[0].split(",")[1:]
    rows = []
    for line in lines[1:]:
        date, *values = line.split(",")
        rows.append((date, "EUR", 1.0))
        rows += [(date, currency.strip(), float(value))
                 for currency, value in zip(currencies, values)
                 if currency.strip() and value.strip() not in ("", "N/A")]
    return rows


def update(db, fetch=fetch_bytes):
    """Store all rates. Returns the latest date held."""
    rows = parse(fetch(URL))
    if not rows:
        raise ValueError("no rates found in the ECB file")
    save_rates(db, rows)
    return max(row[0] for row in rows)
