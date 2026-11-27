"""Add watch flag, brand and model family to every collected listing.

Usage: python -m pipeline.enrich
Rebuilds the `enriched` table from scratch. Needs Watches.csv in the project root.
"""

from ml import watch_filter
from ml.brand_model import Extractor, load_reference
from pipeline import store as database
from pipeline.collect import DB_PATH, ROOT

REFERENCE_PATH = ROOT / "Watches.csv"

TABLE = """
DROP TABLE IF EXISTS enriched;
CREATE TABLE enriched (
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


def read_listings(db):
    return db.execute(
        "SELECT store, product_id, title, vendor, product_type FROM listings "
        "ORDER BY store, product_id"
    ).fetchall()


def enrich(db, reference):
    rows = read_listings(db)
    stores, ids, titles, vendors, kinds = map(list, zip(*rows))
    is_watch = watch_filter.predict(watch_filter.train(titles, kinds), titles, kinds)
    fields = Extractor(reference, vendors).extract(titles, vendors)
    db.executescript(TABLE)
    with db:
        db.executemany(
            "INSERT INTO enriched VALUES (?,?,?,?,?,?,?)",
            [
                # brand and model are only meaningful for watches
                (s, i, flag, *(f if flag else (None,) * 4))
                for s, i, flag, f in zip(stores, ids, is_watch, fields)
            ],
        )
    return len(rows)


def main():
    db = database.connect(DB_PATH)
    total = enrich(db, load_reference(REFERENCE_PATH))
    watches, brand, model = db.execute(
        "SELECT SUM(is_watch), COUNT(brand), COUNT(model) FROM enriched"
    ).fetchone()
    print(f"listings={total} watches={watches} with_brand={brand} with_model={model}")


if __name__ == "__main__":
    main()
