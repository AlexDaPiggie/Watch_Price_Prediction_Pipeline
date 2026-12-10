"""The listings database: every dealer listing and how it changed over time.

A row is added to `states` only when a listing's status or price changes. Each
change also keeps the time of the previous sighting, so a sale is known to have
happened between `previous_seen_at` and `observed_at`.
"""

import html
import json
import re
import sqlite3
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    store TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    status TEXT NOT NULL,          -- ok, partial, suspicious, blocked, error, search
    products INTEGER NOT NULL,
    currency TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS listings (
    store TEXT NOT NULL,
    product_id INTEGER NOT NULL,
    handle TEXT,
    title TEXT,
    vendor TEXT,
    product_type TEXT,
    tags TEXT,
    description TEXT,
    sku TEXT,
    image_url TEXT,
    variants INTEGER,
    published_at TEXT,
    created_at TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    PRIMARY KEY (store, product_id)
);
CREATE TABLE IF NOT EXISTS states (
    store TEXT NOT NULL,
    product_id INTEGER NOT NULL,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    observed_at TEXT NOT NULL,
    previous_seen_at TEXT,         -- NULL on the first sighting
    status TEXT NOT NULL,          -- available, unavailable, missing
    price REAL,
    compare_at_price REAL,
    PRIMARY KEY (store, product_id, run_id)
);
"""

# below this share of the previous count, absent listings are not trusted
SHRINK_LIMIT = 0.5


LABELS_TABLE = """
DROP TABLE IF EXISTS enriched;
CREATE TABLE enriched (            -- what each listing is; rebuilt from scratch
    store TEXT NOT NULL,
    product_id INTEGER NOT NULL,
    is_watch INTEGER NOT NULL,
    brand TEXT,
    brand_source TEXT,
    model TEXT,
    model_source TEXT,
    PRIMARY KEY (store, product_id)
);
"""


def connect(path):
    """Open for writing, creating the tables if needed."""
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def connect_read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def _number(value):
    try:
        return float(value) or None
    except (TypeError, ValueError):
        return None


def plain_text(markup):
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup or ""))
    return re.sub(r"\s+", " ", text).strip()


def summarize_product(product):
    """One status and price per product, from its variants."""
    variants = product.get("variants") or []
    in_stock = [v for v in variants if v.get("available")]
    priced = [v for v in (in_stock or variants) if _number(v.get("price"))]
    cheapest = min(priced, key=lambda v: float(v["price"]), default={})
    images = product.get("images") or []
    return {
        "product_id": product["id"],
        "status": "available" if in_stock else "unavailable",
        "price": _number(cheapest.get("price")),
        "compare_at_price": _number(cheapest.get("compare_at_price")),
        "handle": product.get("handle"),
        "title": product.get("title"),
        "vendor": product.get("vendor"),
        "product_type": product.get("product_type"),
        "tags": json.dumps(product.get("tags") or []),
        "description": plain_text(product.get("body_html")),
        "sku": next((v["sku"] for v in variants if v.get("sku")), None),
        "image_url": images[0].get("src") if images else None,
        "variants": len(variants),
        "published_at": product.get("published_at"),
        "created_at": product.get("created_at"),
    }


def log_failure(db, store, observed_at, status, note):
    with db:
        db.execute(
            "INSERT INTO runs (store, observed_at, status, products, note) VALUES (?,?,?,0,?)",
            (store, observed_at, status, note),
        )


def record(db, store, observed_at, products, complete, currency=None, note=""):
    """Save one visit to a store. Returns counts of what changed."""
    previous = db.execute(
        "SELECT products FROM runs WHERE store=? AND status IN ('ok','suspicious') "
        "ORDER BY id DESC LIMIT 1",
        (store,),
    ).fetchone()
    if not complete:
        status = "partial"
    elif not products or (previous and len(products) < SHRINK_LIMIT * previous[0]):
        status = "suspicious"
    else:
        status = "ok"

    latest = {
        row[0]: row[1:]
        for row in db.execute(
            "SELECT s.product_id, s.status, s.price, s.compare_at_price, l.last_seen "
            "FROM states s JOIN listings l USING (store, product_id) "
            "WHERE s.store=? AND s.run_id = (SELECT MAX(run_id) FROM states x "
            "WHERE x.store=s.store AND x.product_id=s.product_id)",
            (store,),
        )
    }
    counts = {"status": status, "seen": len(products), "new": 0, "changed": 0,
              "sold": 0, "missing": 0}

    with db:
        run_id = db.execute(
            "INSERT INTO runs (store, observed_at, status, products, currency, note) "
            "VALUES (?,?,?,?,?,?)",
            (store, observed_at, status, len(products), currency, note),
        ).lastrowid

        def add_state(product_id, previous_seen, state, price, compare_at):
            db.execute(
                "INSERT INTO states VALUES (?,?,?,?,?,?,?,?)",
                (store, product_id, run_id, observed_at, previous_seen, state, price, compare_at),
            )

        for item in map(summarize_product, products):
            db.execute(
                "INSERT INTO listings VALUES (:store,:product_id,:handle,:title,:vendor,"
                ":product_type,:tags,:description,:sku,:image_url,:variants,:published_at,"
                ":created_at,:now,:now) ON CONFLICT (store, product_id) DO UPDATE SET "
                "handle=:handle, title=:title, vendor=:vendor, product_type=:product_type, "
                "tags=:tags, description=:description, sku=:sku, image_url=:image_url, "
                "variants=:variants, published_at=:published_at, last_seen=:now",
                {**item, "store": store, "now": observed_at},
            )
            current = (item["status"], item["price"], item["compare_at_price"])
            before = latest.get(item["product_id"])
            if before is None:
                counts["new"] += 1
                add_state(item["product_id"], None, *current)
            elif before[:3] != current:
                counts["changed"] += 1
                counts["sold"] += before[0] == "available" and current[0] == "unavailable"
                add_state(item["product_id"], before[3], *current)

        if status == "ok":
            seen = {p["id"] for p in products}
            for product_id, (state, _, _, last_seen) in latest.items():
                if product_id not in seen and state != "missing":
                    counts["missing"] += 1
                    add_state(product_id, last_seen, "missing", None, None)
    return counts


def record_search_results(db, store, observed_at, products, currency, brand):
    """Save watches found by searching a store. Returns how many were saved.

    A search shows only part of a store, so it never marks anything missing, and
    it never erases what the full feed told us about a listing.
    """
    items = [item for item in map(summarize_product, products) if item["price"]]
    with db:
        db.executescript(LABELS_TABLE.replace("DROP TABLE IF EXISTS enriched;", "")
                         .replace("CREATE TABLE enriched", "CREATE TABLE IF NOT EXISTS enriched"))
        run_id = db.execute(
            "INSERT INTO runs (store, observed_at, status, products, currency, note) "
            "VALUES (?,?,'search',?,?,'')",
            (store, observed_at, len(items), currency),
        ).lastrowid
        for item in items:
            key = (store, item["product_id"])
            before = db.execute(
                "SELECT s.status, s.price, s.compare_at_price, l.last_seen "
                "FROM states s JOIN listings l USING (store, product_id) "
                "WHERE s.store=? AND s.product_id=? ORDER BY s.run_id DESC LIMIT 1", key
            ).fetchone()
            if before:
                db.execute("UPDATE listings SET last_seen=? WHERE store=? AND product_id=?",
                           (observed_at, *key))
            else:
                db.execute(
                    "INSERT INTO listings VALUES (:store,:product_id,:handle,:title,:vendor,"
                    ":product_type,:tags,:description,:sku,:image_url,:variants,:published_at,"
                    ":created_at,:now,:now)", {**item, "store": store, "now": observed_at})
            db.execute("INSERT OR IGNORE INTO enriched VALUES (?,?,1,?,'live search',NULL,NULL)",
                       (*key, brand))
            if not before or before[:2] != (item["status"], item["price"]):
                db.execute(
                    "INSERT INTO states VALUES (?,?,?,?,?,?,?,?)",
                    (*key, run_id, observed_at, before[3] if before else None, item["status"],
                     item["price"], before[2] if before else None))
    return len(items)


def last_run_id(db):
    return db.execute("SELECT COALESCE(MAX(id), 0) FROM runs").fetchone()[0]


def failed_runs_after(db, run_id):
    """(store, status) for each visit after `run_id` that was not complete."""
    return db.execute(
        "SELECT store, status FROM runs WHERE id > ? AND status != 'ok' ORDER BY id", (run_id,)
    ).fetchall()


def all_listing_texts(db):
    """(store, product_id, title, vendor, product_type) for every listing."""
    return db.execute(
        "SELECT store, product_id, title, vendor, product_type FROM listings "
        "ORDER BY store, product_id"
    ).fetchall()


def replace_listing_labels(db, rows):
    """rows: (store, product_id, is_watch, brand, brand_source, model, model_source)."""
    db.executescript(LABELS_TABLE)
    with db:
        db.executemany("INSERT INTO enriched VALUES (?,?,?,?,?,?,?)", rows)


def listing_label_counts(db):
    """(watches, with a brand, with a model)."""
    return db.execute("SELECT SUM(is_watch), COUNT(brand), COUNT(model) FROM enriched").fetchone()


def latest_watch_listings(path):
    """Every labelled watch listing with its newest status and price in US dollars.

    price_usd is NULL when there is no exchange rate within a week of the last sighting.
    """
    with closing(connect_read_only(path)) as db:
        has_rates = db.execute("SELECT 1 FROM sqlite_master WHERE name='fx_rates'").fetchone()
        rates_join = """
            LEFT JOIN fx_rates f ON f.currency=r.currency AND f.date=(
                SELECT MAX(date) FROM fx_rates
                WHERE date BETWEEN date(l.last_seen, '-7 days') AND date(l.last_seen)
            ) AND r.currency != 'USD'
            LEFT JOIN fx_rates usd ON usd.currency='USD' AND usd.date=f.date
        """ if has_rates else ""
        converted = "ROUND(s.price / f.per_eur * usd.per_eur, 2)" if has_rates else "NULL"
        db.row_factory = sqlite3.Row
        return db.execute(f"""
            SELECT l.store, l.product_id, l.title, l.description, l.image_url, l.handle, l.last_seen,
                   e.brand, e.model, l.variants, l.product_type, s.status,
                   CASE WHEN r.currency = 'USD' THEN s.price ELSE {converted} END AS price_usd
            FROM listings l JOIN enriched e USING (store, product_id)
            JOIN states s ON s.store=l.store AND s.product_id=l.product_id AND s.run_id=(
                SELECT MAX(x.run_id) FROM states x WHERE x.store=l.store AND x.product_id=l.product_id
            )
            JOIN runs r ON r.id=s.run_id
            {rates_join}
            WHERE e.is_watch=1 AND e.brand IS NOT NULL
            ORDER BY l.store, l.product_id
        """).fetchall()


def available_prices_per_visit(db, store, product_id, since, until):
    """(visit time, price, currency) for each complete visit that saw the listing for sale."""
    return db.execute("""
        SELECT r.observed_at, s.price, COALESCE(sr.currency, r.currency)
        FROM runs r JOIN states s ON s.store=r.store AND s.product_id=?
            AND s.run_id=(SELECT MAX(x.run_id) FROM states x
                          WHERE x.store=r.store AND x.product_id=? AND x.run_id<=r.id)
        JOIN runs sr ON sr.id=s.run_id
        WHERE r.store=? AND r.status='ok' AND r.observed_at BETWEEN ? AND ?
            AND s.status='available' AND s.price>0
    """, (product_id, product_id, store, since, until)).fetchall()


def price_and_listing_date(db, store, product_id):
    """(date listed, last known price in US dollars), or None if either is unknown.

    The price is converted with the rate of the listing date, not of today.
    """
    row = db.execute("""
        SELECT l.published_at, s.price,
               COALESCE(r.currency, (SELECT currency FROM runs x WHERE x.store=s.store
                   AND x.currency IS NOT NULL ORDER BY x.id DESC LIMIT 1))
        FROM listings l JOIN states s USING (store, product_id) JOIN runs r ON r.id=s.run_id
        WHERE l.store=? AND l.product_id=? AND s.price>0 AND l.published_at IS NOT NULL
        ORDER BY s.run_id DESC LIMIT 1
    """, (store, product_id)).fetchone()
    if not row:
        return None
    listed_at, price, currency = row
    if currency != "USD":
        price = _to_usd(db, price, currency, listed_at[:10])
    return (listed_at, price) if price else None


def _to_usd(db, price, currency, day):
    """None when there is no exchange rate within a week before `day`."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='fx_rates'").fetchone():
        return None
    rates = dict(db.execute("""
        SELECT currency, per_eur FROM fx_rates WHERE currency IN (?, 'USD') AND date=(
            SELECT MAX(date) FROM fx_rates WHERE date BETWEEN date(?, '-7 days') AND ?)
    """, (currency, day, day)).fetchall())
    if currency not in rates or "USD" not in rates:
        return None
    return round(price / rates[currency] * rates["USD"], 2)


def days_with_more_listings_than(db, count):
    """(store, day) pairs where the store listed more than `count` products."""
    return set(db.execute("""
        SELECT store, substr(published_at, 1, 10) AS day FROM listings
        WHERE published_at IS NOT NULL GROUP BY store, day HAVING COUNT(*) > ?
    """, (count,)).fetchall())
