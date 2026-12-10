"""Exchange rate table, and the view that shows every price in US dollars.

The `prices_usd` view converts each listing state with the latest rate published
on or before the day it was observed. The original price is kept.
"""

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


def latest_date(db):
    """The newest day that has rates, or None."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fx_rates'").fetchone():
        return None
    return db.execute("SELECT MAX(date) FROM fx_rates").fetchone()[0]


def save_rates(db, rows):
    """rows: (date, currency, units per euro). Existing days are overwritten."""
    db.executescript(SCHEMA)
    with db:
        db.executemany("INSERT OR REPLACE INTO fx_rates VALUES (?,?,?)", rows)
