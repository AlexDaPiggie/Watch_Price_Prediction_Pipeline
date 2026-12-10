"""Catalog retrieval, map projection, and comparable asking prices."""

import math
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

import numpy as np
import pandas as pd
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

from ml.brand_model import ALIASES
from ml.text import find_phrase, normalize
from pipeline.identity import Identity, condition_name, dial_name, reference_key, title_reference


MAX_AGE = timedelta(hours=36)
MIN_COMPS = 3
MARKET_NAMES = {"preowned": "Pre-owned asking", "retail": "New retail asking", "unknown": "Market unclassified"}
PREOWNED_DEALERS = {
    "www.analogshift.com", "www.watchaser.com", "www.craftandtailored.com",
    "www.belmontwatches.com", "bulangandsons.com", "hqmilton.com", "oliverandclarke.com",
    "goldammer.me", "thekeystone.com", "mrwatchley.com",
}


def brand_key(brand):
    key = normalize(brand)
    return normalize(ALIASES.get(key, key))


def listing_market(store, product_type, title):
    text = normalize(f"{product_type or ''} {title or ''}")
    if re.search(r"\b(pre owned|preowned)\b", text):
        return "preowned"
    if normalize(product_type) in {"new", "new watch", "new watches"}:
        return "retail"
    return "preowned" if store in PREOWNED_DEALERS else "unknown"


def secure_url(url):
    try:
        parsed = urlsplit(url or "")
    except ValueError:
        return None
    return url if parsed.scheme == "https" and parsed.hostname and not parsed.username else None


def image_location(url):
    parsed = urlsplit(url)
    return parsed.netloc, parsed.path


@dataclass(frozen=True)
class Listing:
    store: str
    product_id: int
    title: str
    image_url: str | None
    url: str
    status: str
    checked_at: str
    price_usd: float | None
    market: str
    condition: str
    variants: int


@dataclass
class Watch:
    key: Identity
    brand: str
    model: str
    listings: list[Listing] = field(default_factory=list)

    @property
    def label(self):
        return " ".join(filter(None, (self.brand, self.model, self.key.reference,
                                      f"{self.key.dial.title()} dial" if self.key.dial else "")))


def seed_groups(path):
    seed = pd.read_csv(path, usecols=["brand", "model", "ref"], dtype=str).dropna()
    result = defaultdict(Counter)
    for (brand, model, ref), count in seed.value_counts().items():
        key = brand_key(brand)
        reference = reference_key(ref, key)
        if reference and key and normalize(model):
            result[Identity(key, reference)][(brand.strip(), model.strip())] += int(count)
    return result


def collector_rows(db):
    has_fx = db.execute("SELECT 1 FROM sqlite_master WHERE name='fx_rates'").fetchone()
    fx_join = """
        LEFT JOIN fx_rates f ON f.currency=r.currency AND f.date=(
            SELECT MAX(date) FROM fx_rates
            WHERE date BETWEEN date(l.last_seen, '-7 days') AND date(l.last_seen)
        ) AND r.currency != 'USD'
        LEFT JOIN fx_rates usd ON usd.currency='USD' AND usd.date=f.date
    """ if has_fx else ""
    fx_value = "ROUND(s.price / f.per_eur * usd.per_eur, 2)" if has_fx else "NULL"
    return db.execute(f"""
        SELECT l.store, l.product_id, l.title, l.image_url, l.handle, l.last_seen,
               e.brand, e.model, l.variants, l.product_type, s.status,
               CASE WHEN r.currency = 'USD' THEN s.price ELSE {fx_value} END
        FROM listings l JOIN enriched e USING (store, product_id)
        JOIN states s ON s.store=l.store AND s.product_id=l.product_id AND s.run_id=(
            SELECT MAX(x.run_id) FROM states x WHERE x.store=l.store AND x.product_id=l.product_id
        )
        JOIN runs r ON r.id=s.run_id
        {fx_join}
        WHERE e.is_watch=1 AND e.brand IS NOT NULL
        ORDER BY l.store, l.product_id
    """)


def build_catalog(db_path, seed_path, archive_path=None):
    groups = seed_groups(seed_path)
    watches = {}
    for key, labels in groups.items():
        (brand, model), _ = labels.most_common(1)[0]
        watches[key] = Watch(key, ALIASES.get(normalize(brand), brand), model)
    refs = defaultdict(set)
    for key in watches:
        refs[key.brand].add(key.reference)

    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = collector_rows(db)
        for store, product_id, title, image, handle, checked, brand, model, variants, kind, status, price in rows:
            title = title or ""
            key = brand_key(brand)
            reference = title_reference(title, key, refs[key])
            if not reference or not handle:
                continue
            base = watches.get(Identity(key, reference))
            model = base.model if base and base.model else model
            if key == "rolex" and re.search(r"\b(?:oyster perpetual|op)\b", normalize(title)):
                if not model or normalize(model) in {"oyster", "oyster perpetual"}:
                    model = "Oyster Perpetual"
            if key == "rolex" and "daytona" in normalize(title).split():
                model = "Daytona"
            dial = dial_name(title, model) or ""
            identity = Identity(key, reference, dial)
            watch = watches.setdefault(identity, Watch(identity, base.brand if base else brand, model or ""))
            watch.listings.append(Listing(store, product_id, title, secure_url(image),
                                          f"https://{store}/products/{quote(handle, safe='')}",
                                          status, checked, price, listing_market(store, kind, title),
                                          condition_name(title), variants or 0))
    if archive_path and archive_path.is_file():
        with closing(sqlite3.connect(archive_path.resolve().as_uri() + "?mode=ro", uri=True)) as archive:
            for brand, reference, dial in archive.execute("SELECT DISTINCT brand, reference, dial FROM observations"):
                key = Identity(brand, reference, dial)
                base = watches.get(Identity(brand, reference))
                watches.setdefault(key, Watch(key, base.brand if base else brand.title(), base.model if base else ""))
    return WatchMap(watches)


def fresh(listing, now):
    checked = datetime.fromisoformat(listing.checked_at)
    return timedelta() <= now - checked <= MAX_AGE


class WatchMap:
    def __init__(self, watches):
        self.watches = watches
        self.items = list(sorted(watches))
        self.index = {key: i for i, key in enumerate(self.items)}
        self.brands = {key.brand: watches[key].brand for key in self.items}
        self.references = defaultdict(set)
        self.variants = defaultdict(list)
        self.by_reference = defaultdict(set)
        for key in self.items:
            self.references[key.brand].add(key.reference)
            self.variants[key.brand, key.reference].append(key)
            self.by_reference[key.reference].add(key.brand)
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), dtype=np.float32)
        self.vectors = self.vectorizer.fit_transform([watches[key].label for key in self.items])
        self.coords = TruncatedSVD(n_components=2, random_state=42).fit_transform(self.vectors)
        self.coords = (self.coords - self.coords.mean(axis=0)) / np.maximum(self.coords.std(axis=0), 1e-6)

    def point(self, key):
        watch = self.watches[key]
        x, y = self.coords[self.index[key]]
        return {"brand": watch.brand, "model": watch.model, "reference": key.reference,
                "dial": key.dial, "label": watch.label, "x": float(x), "y": float(y)}

    def points(self, limit=2400):
        step = max(1, math.ceil(len(self.items) / limit))
        return [self.point(key) for key in self.items[::step]]

    def neighbors(self, text, target=None, brand=None, limit=8):
        query = self.vectors[self.index[target]] if target else self.vectorizer.transform([text])
        scores = (self.vectors @ query.T).toarray().ravel()
        ranked = np.argsort(-scores, kind="stable")
        return [{**self.point(self.items[i]), "similarity": float(scores[i])}
                for i in ranked if scores[i] >= .22 and self.items[i] != target
                and (not brand or self.items[i].brand == brand)][:limit]

    def search(self, text, selected=None, now=None):
        now = now or datetime.now(timezone.utc)
        if selected:
            brand = brand_key(selected.brand)
            reference = reference_key(selected.reference, brand)
            model = " ".join(self.watches[key].model for key in self.variants.get((brand, reference), []))
            dial = dial_name(f"{selected.dial} dial", model) or normalize(selected.dial)
        else:
            phrase = find_phrase(normalize(text), {**self.brands, **ALIASES})
            brand = brand_key(phrase)
            known = self.references.get(brand, ()) if brand else self.by_reference
            reference = title_reference(text, brand, known)
            if not brand and reference and len(self.by_reference[reference]) == 1:
                brand = next(iter(self.by_reference[reference]))
            options = self.variants.get((brand, reference), [])
            model = " ".join(self.watches[key].model for key in options)
            dial = dial_name(text, model) or ""
        options = self.variants.get((brand, reference), [])
        identity = Identity(brand, reference, dial) if reference else None
        explicit_variants = [key for key in options if key.dial]
        target = identity if identity in options and (dial or not explicit_variants) else None
        neighbors = self.neighbors(text, target, brand) if target or brand in self.brands else []
        watch = self.watches.get(target)
        return {
            "match": "exact" if watch else "choose_variant" if explicit_variants else "similar" if neighbors else "unknown",
            "watch": self.point(target) if watch else None,
            "variants": [self.point(key) for key in explicit_variants],
            "neighbors": neighbors,
            "image": self.image(watch) if watch else None,
            "prices": self.prices(watch, now) if watch else [],
        }

    def image(self, watch):
        # The collected image represents a whole product. Only single-variant
        # listings with an explicit dial can supply a variant photo. Suppress
        # images reused by sellers for conflicting dials of the same reference.
        if not watch.key.dial:
            return None
        conflicts = {
            image_location(row.image_url)
            for key in self.variants[watch.key.brand, watch.key.reference] if key.dial and key != watch.key
            for row in self.watches[key].listings if row.image_url
        }
        candidates = [row for row in watch.listings if row.variants == 1 and row.image_url
                      and image_location(row.image_url) not in conflicts]
        row = max(candidates, key=lambda listing: (listing.status == "available", listing.checked_at), default=None)
        return {"url": row.image_url, "source": row.url} if row else None

    @staticmethod
    def prices(watch, now):
        grouped = defaultdict(list)
        for row in watch.listings:
            if row.variants == 1 and row.status == "available" and row.price_usd and row.price_usd > 0 and fresh(row, now):
                grouped[row.market, row.condition].append(row)
        results = []
        for (market, condition), rows in sorted(grouped.items()):
            prices = [row.price_usd for row in rows]
            enough = market != "unknown" and len(rows) >= MIN_COMPS and len({row.store for row in rows}) >= 2
            bounds = np.quantile(prices, [.25, .75]).tolist() if enough else None
            results.append({"market": MARKET_NAMES[market], "condition": condition, "range": bounds,
                            "count": len(rows), "comparables": [
                                {"title": row.title, "url": row.url, "price_usd": row.price_usd,
                                 "checked_at": row.checked_at} for row in rows[:30]]})
        return results
