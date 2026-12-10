"""Group dealer listings into watches: one Watch per brand + reference + dial."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from urllib.parse import quote

import pandas as pd

import config
from database.listings_db import latest_watch_listings
from database.price_archive import watches_in_archive
from watch_matching.brand_and_model_extractor import ALIASES
from watch_matching.text_normalization import normalize
from watch_matching.watch_identity import (
    WatchIdentity, condition_in_title, dial_color_in_title, normalize_brand,
    normalize_reference, reference_in_description, reference_in_title,
)
from web_links import https_url_or_none


@dataclass(frozen=True)
class Listing:
    """One watch for sale (or sold) on a dealer website."""
    store: str
    product_id: int
    title: str
    image_url: str | None
    url: str
    status: str
    checked_at: str
    price_usd: float | None
    market: str           # preowned, retail or unknown
    condition: str
    variants: int


@dataclass
class Watch:
    key: WatchIdentity
    brand: str
    model: str
    listings: list[Listing] = field(default_factory=list)

    @property
    def label(self):
        return " ".join(filter(None, (self.brand, self.model, self.key.reference,
                                      f"{self.key.dial.title()} dial" if self.key.dial else "")))


def market_of_listing(store, product_type, title):
    """Is this a pre-owned or a new retail price?"""
    text = normalize(f"{product_type or ''} {title or ''}")
    if re.search(r"\b(pre owned|preowned)\b", text):
        return "preowned"
    if normalize(product_type) in {"new", "new watch", "new watches"}:
        return "retail"
    return "preowned" if store in config.PREOWNED_ONLY_DEALERS else "unknown"


def reference_watches(csv_path):
    """Known watches from the reference CSV, without listings."""
    rows = pd.read_csv(csv_path, usecols=["brand", "model", "ref"], dtype=str).dropna()
    names = defaultdict(Counter)
    for (brand, model, ref), count in rows.value_counts().items():
        key = normalize_brand(brand)
        reference = normalize_reference(ref, key)
        if reference and key and normalize(model):
            names[WatchIdentity(key, reference)][(brand.strip(), model.strip())] += int(count)
    watches = {}
    for identity, spellings in names.items():
        (brand, model), _ = spellings.most_common(1)[0]
        watches[identity] = Watch(identity, ALIASES.get(normalize(brand), brand), model)
    return watches


def _model_name(brand_key, title, model):
    # Rolex titles often name the line when the extracted model does not
    if brand_key == "rolex" and re.search(r"\b(?:oyster perpetual|op)\b", normalize(title)):
        if not model or normalize(model) in {"oyster", "oyster perpetual"}:
            model = "Oyster Perpetual"
    if brand_key == "rolex" and "daytona" in normalize(title).split():
        model = "Daytona"
    return model


def build_watch_catalog(listings_db_path, reference_csv_path, archive_db_path=None):
    """All known watches as {WatchIdentity: Watch}, with their dealer listings."""
    watches = reference_watches(reference_csv_path)
    known_references = defaultdict(set)
    for identity in watches:
        known_references[identity.brand].add(identity.reference)

    for row in latest_watch_listings(listings_db_path):
        title = row["title"] or ""
        brand = normalize_brand(row["brand"])
        reference = (reference_in_title(title, brand, known_references[brand])
                     or reference_in_description(row["description"], brand))
        if not reference or not row["handle"]:
            continue
        base = watches.get(WatchIdentity(brand, reference))
        model = _model_name(brand, title, base.model if base and base.model else row["model"])
        identity = WatchIdentity(brand, reference, dial_color_in_title(title, model) or "")
        watch = watches.setdefault(identity, Watch(identity, base.brand if base else row["brand"], model or ""))
        watch.listings.append(Listing(
            store=row["store"],
            product_id=row["product_id"],
            title=title,
            image_url=https_url_or_none(row["image_url"]),
            url=f"https://{row['store']}/products/{quote(row['handle'], safe='')}",
            status=row["status"],
            checked_at=row["last_seen"],
            price_usd=row["price_usd"],
            market=market_of_listing(row["store"], row["product_type"], title),
            condition=condition_in_title(title),
            variants=row["variants"] or 0,
        ))

    # watches that only have archived prices must be searchable too
    for brand, reference, dial in watches_in_archive(archive_db_path):
        identity = WatchIdentity(brand, reference, dial)
        base = watches.get(WatchIdentity(brand, reference))
        watches.setdefault(identity, Watch(identity, base.brand if base else brand.title(),
                                           base.model if base else ""))
    return watches
