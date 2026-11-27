"""Score the watch filter and brand/model extraction on the labelled test sample.

Usage: python -m ml.evaluate [--errors]
Test listings are never used to train the watch filter.
"""

import csv
import sys

from ml import watch_filter
from ml.brand_model import Extractor, load_reference
from ml.text import normalize
from pipeline import store as database
from pipeline.collect import DB_PATH, ROOT
from pipeline.enrich import REFERENCE_PATH, read_listings

LABELS_PATH = ROOT / "labels" / "titles_test.csv"


def same_family(predicted, truth):
    """Equal, or one extends the other by whole words ('GMT-Master' / 'GMT-Master II')."""
    a, b = f"{normalize(predicted)} ", f"{normalize(truth)} "
    return a.startswith(b) or b.startswith(a)


def ratio(hits, total):
    return f"{hits}/{total} = {hits / total:.1%}" if total else "n/a"


def score_filter(name, predicted, truth):
    pairs = list(zip(predicted, truth))
    watches = [p for p, t in pairs if t]
    others = [p for p, t in pairs if not t]
    print(f"  {name:18} accuracy {ratio(sum(p == t for p, t in pairs), len(pairs)):18}"
          f" watches kept {ratio(sum(watches), len(watches)):18}"
          f" non-watches removed {ratio(len(others) - sum(others), len(others))}")


def score_extraction(name, predicted, rows):
    brand_ok = sum(
        b is not None and normalize(b) == normalize(r["brand"]) for (b, _), r in zip(predicted, rows)
    )
    labelled = [(m, r["model"]) for (_, m), r in zip(predicted, rows) if r["model"]]
    given = [(m, r["model"]) for (_, m), r in zip(predicted, rows) if m]
    found = sum(bool(m) and same_family(m, t) for m, t in labelled)
    right = sum(bool(t) and same_family(m, t) for m, t in given)
    print(f"  {name:18} brand correct {ratio(brand_ok, len(rows)):18}"
          f" model found {ratio(found, len(labelled)):18} model right when given {ratio(right, len(given))}")


def main():
    db = database.connect(DB_PATH)
    everything = read_listings(db)
    by_key = {(s, str(i)): (t, v, k) for s, i, t, v, k in everything}
    with LABELS_PATH.open(encoding="utf-8") as f:
        labels = list(csv.DictReader(f))
    held_out = {(r["store"], r["product_id"]) for r in labels}
    training = [row for row in everything if (row[0], str(row[1])) not in held_out]

    titles, vendors, kinds = map(list, zip(*(by_key[(r["store"], r["product_id"])] for r in labels)))
    truth = [r["is_watch"] == "1" for r in labels]

    model = watch_filter.train([r[2] for r in training], [r[4] for r in training])
    print(f"Watch filter ({len(labels)} listings, {truth.count(False)} are not watches)")
    score_filter("keep everything", [True] * len(truth), truth)
    score_filter("type rules", [watch_filter.type_rule(k) is not False for k in kinds], truth)
    score_filter("classifier", model.predict([normalize(t) for t in titles]).tolist(), truth)
    combined = watch_filter.predict(model, titles, kinds)
    score_filter("rules+classifier", combined, truth)

    extractor = Extractor(load_reference(REFERENCE_PATH), [r[3] for r in everything])
    watch_rows = [r for r in labels if r["is_watch"] == "1"]
    index = [i for i, t in enumerate(truth) if t]
    w_titles = [titles[i] for i in index]
    w_vendors = [vendors[i] for i in index]
    print(f"\nBrand and model ({len(watch_rows)} watches)")
    shop_field = [(extractor.brands.get(normalize(v)), None) for v in w_vendors]
    score_extraction("shop brand field", shop_field, watch_rows)
    rules = []
    for title, vendor in zip(w_titles, w_vendors):
        brand = extractor.brand_from_rules(title, vendor)
        rules.append((brand, extractor.model_from_rules(title, brand)))
    score_extraction("dictionary", rules, watch_rows)
    full = extractor.extract(w_titles, w_vendors)
    score_extraction("dictionary+model", [(b, m) for b, _, m, _ in full], watch_rows)

    if "--errors" in sys.argv:
        print("\nFilter errors")
        for title, p, t in zip(titles, combined, truth):
            if p != t:
                print(f"  said {'watch' if p else 'not watch'}: {title[:90]}")
        print("\nBrand errors, and model errors")
        for title, (brand, _, family, _), r in zip(w_titles, full, watch_rows):
            if normalize(brand or "") != normalize(r["brand"]):
                print(f"  brand {brand!r} should be {r['brand']!r}: {title[:80]}")
            elif r["model"] and not (family and same_family(family, r["model"])):
                print(f"  model {family!r} should be {r['model']!r}: {title[:80]}")


if __name__ == "__main__":
    main()
