"""Find a watch in the catalog from typed text or from brand + reference + dial."""

from collections import defaultdict
from urllib.parse import urlsplit

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from watch_matching.brand_and_model_extractor import ALIASES
from watch_matching.text_normalization import find_phrase, normalize
from watch_matching.watch_identity import (
    WatchIdentity, dial_color_in_title, normalize_brand, normalize_reference,
    reference_in_query, reference_in_title,
)

MIN_SIMILARITY = .22


def _image_location(url):
    parsed = urlsplit(url)
    return parsed.netloc, parsed.path


class CatalogSearch:
    def __init__(self, watches):
        self.watches = watches
        self.identities = list(sorted(watches))
        self.position = {identity: i for i, identity in enumerate(self.identities)}
        self.brand_names = {identity.brand: watches[identity].brand for identity in self.identities}
        self.references_by_brand = defaultdict(set)
        self.dial_variants = defaultdict(list)
        self.brands_by_reference = defaultdict(set)
        for identity in self.identities:
            self.references_by_brand[identity.brand].add(identity.reference)
            self.dial_variants[identity.brand, identity.reference].append(identity)
            self.brands_by_reference[identity.reference].add(identity.brand)
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), dtype=np.float32)
        self.vectors = self.vectorizer.fit_transform([watches[i].label for i in self.identities])

    def summary(self, identity):
        watch = self.watches[identity]
        return {"brand": watch.brand, "model": watch.model, "reference": identity.reference,
                "dial": identity.dial, "label": watch.label}

    def watch_for(self, summary):
        """The Watch behind a summary returned by search."""
        return self.watches[WatchIdentity(normalize_brand(summary["brand"]), summary["reference"], summary["dial"])]

    def listings_of_reference(self, brand, reference, dial=None):
        """Dealer listings of one reference. With no dial, all dials together."""
        brand = normalize_brand(brand)
        variants = self.dial_variants.get((brand, normalize_reference(reference, brand)), [])
        return [listing for identity in variants if dial is None or identity.dial == dial
                for listing in self.watches[identity].listings]

    def similar_watches(self, text, target=None, brand=None, limit=8):
        query = self.vectors[self.position[target]] if target else self.vectorizer.transform([text])
        scores = (self.vectors @ query.T).toarray().ravel()
        ranked = np.argsort(-scores, kind="stable")
        return [{**self.summary(self.identities[i]), "similarity": float(scores[i])}
                for i in ranked if scores[i] >= MIN_SIMILARITY and self.identities[i] != target
                and (not brand or self.identities[i].brand == brand)][:limit]

    def _read_selection(self, selected):
        """Brand, reference and dial from the fields a user filled in."""
        brand = normalize_brand(selected.brand)
        reference = normalize_reference(selected.reference, brand)
        model = " ".join(self.watches[i].model for i in self.dial_variants.get((brand, reference), []))
        dial = dial_color_in_title(f"{selected.dial} dial", model) or normalize(selected.dial)
        return brand, reference, dial

    def _read_text(self, text):
        """Brand, reference and dial from free text."""
        phrase = find_phrase(normalize(text), {**self.brand_names, **ALIASES})
        brand = normalize_brand(phrase)
        known = self.references_by_brand.get(brand, ()) if brand else self.brands_by_reference
        reference = reference_in_title(text, brand, known)
        if not brand and reference and len(self.brands_by_reference[reference]) == 1:
            brand = next(iter(self.brands_by_reference[reference]))
        model = " ".join(self.watches[i].model for i in self.dial_variants.get((brand, reference), []))
        return brand, reference, dial_color_in_title(text, model) or ""

    def search(self, text, selected=None):
        """match is exact, choose_variant (pick a dial), similar or unknown.

        `asked` is the brand and reference we understood, even if we do not have it.
        """
        brand, reference, dial = self._read_selection(selected) if selected else self._read_text(text)
        wanted = reference or (reference_in_query(text, brand) if brand else None)
        asked = ({"brand": self.brand_names.get(brand, brand.title()), "reference": wanted}
                 if brand and wanted else None)
        options = self.dial_variants.get((brand, reference), [])
        identity = WatchIdentity(brand, reference, dial) if reference else None
        with_dial = [i for i in options if i.dial]
        target = identity if identity in options and (dial or not with_dial) else None
        similar = self.similar_watches(text, target, brand) if target or brand in self.brand_names else []
        watch = self.watches.get(target)
        return {
            "match": "exact" if watch else "choose_variant" if with_dial else "similar" if similar else "unknown",
            "watch": self.summary(target) if watch else None,
            "variants": [self.summary(i) for i in with_dial],
            "neighbors": similar,
            "image": self.photo(watch) if watch else None,
            "asked": asked,
        }

    def photo(self, watch):
        # The collected image represents a whole product. Only single-variant
        # listings with an explicit dial can supply a variant photo. Suppress
        # images reused by sellers for conflicting dials of the same reference.
        if not watch.key.dial:
            return None
        conflicts = {
            _image_location(row.image_url)
            for other in self.dial_variants[watch.key.brand, watch.key.reference]
            if other.dial and other != watch.key
            for row in self.watches[other].listings if row.image_url
        }
        candidates = [row for row in watch.listings if row.variants == 1 and row.image_url
                      and _image_location(row.image_url) not in conflicts]
        row = max(candidates, key=lambda listing: (listing.status == "available", listing.checked_at), default=None)
        return {"url": row.image_url, "source": row.url} if row else None
