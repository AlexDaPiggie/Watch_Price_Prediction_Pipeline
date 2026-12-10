"""Mark each collected listing: is it a watch, which brand, which model.

Usage: python -m watch_matching.label_collected_listings
Rebuilds the labels from scratch. Needs the reference watches CSV (see config.py).
"""

import config
from database import listings_db
from watch_matching import is_watch_classifier
from watch_matching.brand_and_model_extractor import Extractor, load_reference


def label_listings(db, reference):
    rows = listings_db.all_listing_texts(db)
    stores, ids, titles, vendors, kinds = map(list, zip(*rows))
    classifier = is_watch_classifier.train(titles, kinds)
    is_watch = is_watch_classifier.predict(classifier, titles, kinds)
    fields = Extractor(reference, vendors).extract(titles, vendors)
    listings_db.replace_listing_labels(db, [
        # brand and model are only meaningful for watches
        (s, i, flag, *(f if flag else (None,) * 4))
        for s, i, flag, f in zip(stores, ids, is_watch, fields)
    ])
    return len(rows)


def main():
    db = listings_db.connect(config.LISTINGS_DB_PATH)
    total = label_listings(db, load_reference(config.REFERENCE_WATCHES_CSV))
    watches, brand, model = listings_db.listing_label_counts(db)
    print(f"listings={total} watches={watches} with_brand={brand} with_model={model}")


if __name__ == "__main__":
    main()
