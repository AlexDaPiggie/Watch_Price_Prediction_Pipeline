"""Is a listing a watch, or a strap, clock, bag, jewelry...?

Rules read the shop's product type when it is clear. A text classifier, trained on
the titles of clearly typed listings, decides the rest.
"""

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union

from watch_matching.text_normalization import normalize

WATCH_TYPES = {
    "watch", "watches", "vintage watches", "modern watches", "neo vintage watches",
    "timepiece", "modern timepiece", "magnus walker timepiece", "wrist watch", "montre",
    "pre owned watch", "pre owned watches", "custom watches", "custom bezel",
    # one shop sorts watches by stock kind, with accessories typed separately
    "new", "pre owned", "poc", "nap",
}
OTHER_TYPES = {
    "strap", "strap for", "watch strap", "watch bands", "nato", "bracelet", "bag",
    "watch box", "watch pouch", "watch roll", "watch tool", "tool", "tools", "book",
    "accessory", "accessories", "accesories", "watch accessories", "clock", "vintage ads",
    "vintage collectibles", "merch", "necklace", "earrings", "engagement ring",
    "sun glasses", "wallets & money clips", "doxa rubber strap", "jewelry", "pendent", "pendant",
}


def type_rule(product_type):
    """True, False, or None when the shop's type does not settle it."""
    kind = normalize(product_type)
    if kind in WATCH_TYPES:
        return True
    if kind in OTHER_TYPES:
        return False
    return None


def train(titles, product_types):
    """Fit on listings whose type is clear. The type itself is not a feature."""
    labelled = [(normalize(t), type_rule(k)) for t, k in zip(titles, product_types)]
    labelled = [(t, y) for t, y in labelled if y is not None]
    features = make_union(
        TfidfVectorizer(ngram_range=(1, 2), min_df=2),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3),
    )
    model = make_pipeline(features, LogisticRegression(class_weight="balanced", max_iter=2000, C=4))
    model.fit([t for t, _ in labelled], [y for _, y in labelled])
    return model


def predict(model, titles, product_types):
    """Rule where it is clear, classifier otherwise. Returns a list of bools."""
    scores = model.predict([normalize(t) for t in titles])
    rules = map(type_rule, product_types)
    return [bool(score) if rule is None else rule for rule, score in zip(rules, scores)]
