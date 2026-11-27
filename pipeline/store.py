"""SQLite history of listings.

A row is added to `states` only when a listing's status or price changes. Each
change also keeps the time of the previous sighting, so a sale is known to have
happened between `previous_seen_at` and `observed_at`.
"""

import html
import json
import re
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    store TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    status TEXT NOT NULL,          -- ok, partial, suspicious, blocked, error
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


def connect(path):
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def _number(value):
    try:
        return float(value) or None
    except (TypeError, ValueError):
        return None


def _plain_text(markup):
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup or ""))
    return re.sub(r"\s+", " ", text).strip()


def summarize(product):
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
        "description": _plain_text(product.get("body_html")),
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

        for item in map(summarize, products):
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
