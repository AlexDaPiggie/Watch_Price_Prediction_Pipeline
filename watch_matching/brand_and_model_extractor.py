"""Brand and model family from a listing.

Dictionary first (title, then the shop's brand field). A text classifier trained on
the older luxury listings dataset fills gaps when it is confident.
"""

from collections import Counter

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.pipeline import make_pipeline

from watch_matching.text_normalization import find_phrase, normalize

# values some shops put in the brand field that are not watch brands
NOT_BRANDS = {
    "watchaser", "oliver & clarke", "oliver & clarke vintage watches", "belmont watches",
    "pre owned", "new", "thebelmontwatch", "jewelry", "hq milton", "hqmiltondev", "other",
    "craft & tailored",
}
ALIASES = {
    "jlc": "Jaeger-LeCoultre", "jaeger lecoultre": "Jaeger-LeCoultre",
    "patek": "Patek Philippe", "patek philippe": "Patek Philippe",
    "audemars piguet": "Audemars Piguet", "vacheron": "Vacheron Constantin",
    "universal geneve": "Universal Geneve", "tag heuer": "TAG Heuer",
    "grand seiko": "Grand Seiko", "mathey tissot": "Mathey-Tissot",
    "baume and mercier": "Baume & Mercier", "baume & mercier": "Baume & Mercier",
    "fp journe": "F.P. Journe", "f p journe": "F.P. Journe", "iwc": "IWC",
    "girard perregaux": "Girard-Perregaux",
    "kurono": "Kurono Tokyo", "kurono tokyo": "Kurono Tokyo", "marathon watch": "Marathon",
    "nivada": "Nivada Grenchen", "nivada grenchen": "Nivada Grenchen",
    "nomos glashutte": "NOMOS", "nomos": "NOMOS", "schaumburg": "Schaumburg Watch",
    "schaumburg watch": "Schaumburg Watch", "rolex custom": "Rolex",
    # product lines that some shops put in the brand field
    **{f"seiko {line}": "Seiko" for line in
       ("5 sports", "astron", "discover more", "essentials", "lx line", "presage", "prospex")},
}
# collection names too generic to identify anything
GENERIC_MODELS = {
    "vintage", "chronograph", "automatic", "quartz", "lady", "ladies", "classic", "date",
    "gmt", "chronometer", "diamond", "gold", "steel", "dial", "sport", "watch", "dress",
    "perpetual", "calendar", "moonphase", "diver", "military", "professional", "limited",
}
MIN_VENDOR_COUNT = 3
MIN_CLASS_ROWS = 50
CONFIDENCE = 0.9


def build_brands(vendors, reference_brands):
    """Normalized phrase -> brand name, from shop brand fields and the reference set."""
    names = {}
    counts = Counter(v.strip() for v in vendors if v)
    for name in list(reference_brands) + [v for v, n in counts.most_common() if n >= MIN_VENDOR_COUNT]:
        key = normalize(name)
        if len(key) > 2 and key not in NOT_BRANDS:
            names.setdefault(key, name)
    names.update(ALIASES)
    return names


def build_families(reference):
    """brand -> {phrase: family}. A family is the shortest model name that others extend."""
    families = {}
    for brand, group in reference.groupby("brand"):
        counts = Counter(normalize(m) for m in group["model"])
        display = {normalize(m): m for m in group["model"]}
        keys = sorted(
            (k for k, n in counts.items() if n >= 5 and len(k) > 2 and k not in GENERIC_MODELS),
            key=len,
        )
        kept = []
        for key in keys:
            if not any(f" {key} ".startswith(f" {short} ") for short in kept):
                kept.append(key)
        families[brand] = {k: display[k] for k in kept}
    return families


def load_reference(path):
    """Rows with a brand and model. Rows without a title use model and reference as text.

    Whole brands (Rolex among them) have no titles in this dataset, so requiring a
    title would silently drop them.
    """
    frame = pd.read_csv(path, usecols=["name", "brand", "model", "ref"], dtype=str)
    frame = frame.dropna(subset=["brand", "model"])
    fallback = frame["model"] + " " + frame["ref"].fillna("")
    frame["text"] = frame["name"].fillna(fallback).map(normalize)
    return frame


def _classifier(texts, labels):
    model = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=3, sublinear_tf=True),
        SGDClassifier(loss="log_loss", alpha=1e-6, random_state=0, n_jobs=-1),
    )
    return model.fit(texts, labels)


class Extractor:
    def __init__(self, reference, vendors):
        self.brands = build_brands(vendors, reference["brand"].unique())
        self.families = build_families(reference)
        # hide the brand name in half the rows so model words must carry the signal
        masked = [
            text.replace(normalize(brand), " ") if i % 2 else text
            for i, (text, brand) in enumerate(zip(reference["text"], reference["brand"]))
        ]
        self.brand_classifier = _classifier(masked, reference["brand"])
        family = [
            find_phrase(normalize(m), self.families.get(b, {}))
            for b, m in zip(reference["brand"], reference["model"])
        ]
        labelled = pd.DataFrame({"text": reference["text"], "family": family,
                                 "brand": reference["brand"]}).dropna()
        sizes = labelled["family"].value_counts()
        labelled = labelled[labelled["family"].isin(sizes[sizes >= MIN_CLASS_ROWS].index)]
        self.family_classifier = _classifier(labelled["text"], labelled["family"])

    def brand_from_rules(self, title, vendor):
        found = find_phrase(normalize(title), self.brands)
        return found or self.brands.get(normalize(vendor))

    def model_from_rules(self, title, brand):
        return find_phrase(normalize(title), self.families.get(brand, {}))

    @staticmethod
    def _confident(classifier, texts):
        probabilities = classifier.predict_proba(texts)
        return [
            classifier.classes_[row.argmax()] if row.max() >= CONFIDENCE else None
            for row in probabilities
        ]

    def extract(self, titles, vendors):
        """Return (brand, brand_source, model, model_source) per listing."""
        texts = [normalize(t) for t in titles]
        brand_guess = self._confident(self.brand_classifier, texts)
        family_guess = self._confident(self.family_classifier, texts)
        results = []
        for title, vendor, b_guess, f_guess in zip(titles, vendors, brand_guess, family_guess):
            brand = self.brand_from_rules(title, vendor)
            brand_source = "dictionary" if brand else None
            if not brand and b_guess:
                brand, brand_source = b_guess, "classifier"
            model = self.model_from_rules(title, brand)
            model_source = "dictionary" if model else None
            # a guessed family must belong to the brand already found
            if not model and f_guess in self.families.get(brand, {}).values():
                model, model_source = f_guess, "classifier"
            results.append((brand, brand_source, model, model_source))
        return results
