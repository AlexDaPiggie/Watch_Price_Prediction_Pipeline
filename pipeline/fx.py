"""Daily exchange rates from the European Central Bank, and prices in US dollars.

The `prices_usd` view converts each listing state with the latest rate published
on or before the day it was observed. The original price is kept.
"""

import re

from pipeline.web import fetch

# the last 90 days, so rates for missed days are filled in too
URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"

SCHEMA = """
CREATE TABLE IF NOT EXISTS fx_rates (
    date TEXT NOT NULL,
    currency TEXT NOT NULL,
    per_eur REAL NOT NULL,
    PRIMARY KEY (date, currency)
);
DROP VIEW IF EXISTS prices_usd;
CREATE VIEW prices_usd AS
WITH priced AS (
    SELECT s.*,
        COALESCE(r.currency, (SELECT currency FROM runs x WHERE x.store = s.store
                              AND x.currency IS NOT NULL ORDER BY x.id DESC LIMIT 1)) AS currency,
        (SELECT MAX(date) FROM fx_rates WHERE date <= substr(s.observed_at, 1, 10)) AS rate_date
    FROM states s JOIN runs r ON r.id = s.run_id
)
SELECT store, product_id, run_id, observed_at, previous_seen_at, status, price, currency,
    ROUND(price
        / (SELECT per_eur FROM fx_rates f WHERE f.date = rate_date AND f.currency = priced.currency)
        * (SELECT per_eur FROM fx_rates f WHERE f.date = rate_date AND f.currency = 'USD'), 2)
        AS price_usd,
    rate_date
FROM priced;
"""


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
    db.executescript(SCHEMA)
    with db:
        db.executemany("INSERT OR REPLACE INTO fx_rates VALUES (?,?,?)", rows)
    return max(row[0] for row in rows)
