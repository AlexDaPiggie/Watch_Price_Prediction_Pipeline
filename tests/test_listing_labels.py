import pandas as pd

from watch_matching.brand_and_model_extractor import Extractor, build_brands, build_families
from watch_matching.is_watch_classifier import type_rule
from watch_matching.text_normalization import find_phrase, normalize


def test_normalize_strips_accents_and_punctuation():
    assert normalize("Universal Genève 'Pole-router'") == "universal geneve pole router"


def test_earliest_then_longest_phrase_wins():
    brands = {"seiko": "Seiko", "grand seiko": "Grand Seiko", "cartier": "Cartier"}
    assert find_phrase("grand seiko dial by cartier", brands) == "Grand Seiko"
    assert find_phrase("seikosha clock", brands) is None


def test_type_rule_leaves_unclear_types_open():
    assert type_rule("Vintage Watches") is True
    assert type_rule("Strap For") is False
    assert type_rule("") is None


def test_shop_name_is_not_a_brand():
    brands = build_brands(["WATCHASER"] * 5 + ["Doxa"] * 3 + ["Once"], ["Rolex"])
    assert set(brands.values()) >= {"Doxa", "Rolex"}
    assert "watchaser" not in brands and "once" not in brands


def test_family_is_the_shortest_shared_name():
    reference = pd.DataFrame({
        "brand": ["Rolex"] * 10,
        "model": ["Submariner"] * 5 + ["Submariner Date"] * 5,
    })
    assert build_families(reference) == {"Rolex": {"submariner": "Submariner"}}


def test_title_beats_a_wrong_shop_brand_field():
    extractor = Extractor.__new__(Extractor)  # rules only, no classifier training
    extractor.brands = {"tudor": "Tudor", "rolex": "Rolex"}
    assert extractor.brand_from_rules("Tudor Submariner 9410", "Rolex") == "Tudor"
    assert extractor.brand_from_rules("1980 Submariner", "Rolex") == "Rolex"


def test_product_lines_count_as_their_brand():
    brands = build_brands(["Seiko Prospex"] * 5 + ["Marathon Watch"] * 5, ["Seiko"])
    assert find_phrase("seiko prospex sla049", brands) == "Seiko"
    assert brands["seiko prospex"] == "Seiko" and brands["marathon watch"] == "Marathon"
