"""What identifies a watch (brand, reference number, dial color) and how to read it from text.

Careful on purpose: when a title is ambiguous the answer is None.
"""

import re
from dataclasses import dataclass

from watch_matching.brand_and_model_extractor import ALIASES
from watch_matching.text_normalization import normalize


REFERENCE_TOKEN = r"[A-Z0-9]+(?:[./-][A-Z0-9]+)*"
MARKED = re.compile(r"\b(?:ref(?:erence)?|mpn)\b\s*[.:#]?\s*(" + REFERENCE_TOKEN + r")", re.I)
# A "Reference: X" line in a description. The colon is required: running text often
# mentions other references. Bracelet, clasp and buckle numbers are not the watch's.
DESCRIPTION_FIELD = re.compile(
    r"(?<!BRACELET )(?<!CLASP )(?<!BUCKLE )\bREF(?:ERENCE)?\.?(?: (?:NO|NUMBER)\.?)? ?: ?("
    + REFERENCE_TOKEN + r")")
ROLEX = re.compile(r"\bM?(\d{4,6}[A-Z]{0,4})(?:-\d{4})?(?![\w.-])", re.I)
DIALS = {
    "white": "white", "black": "black", "blue": "blue", "green": "green",
    "yellow": "yellow", "pink": "pink", "red": "red", "silver": "silver",
    "champagne": "champagne", "brown": "brown", "grey": "gray", "gray": "gray",
    "purple": "purple", "orange": "orange", "salmon": "salmon",
    "turquoise": "turquoise", "tiffany blue": "turquoise", "turquoise blue": "turquoise",
    "mustard yellow": "yellow", "coral red": "red", "ice blue": "ice blue",
    "mother of pearl": "mother of pearl",
}
DIAL_PHRASE = "|".join(sorted(DIALS, key=len, reverse=True))
EXPLICIT_DIAL = re.compile(rf"\b({DIAL_PHRASE})(?: sunburst| lacquer| matte| gloss)? dial\b")
OYSTER_DIAL = re.compile(rf"\b({DIAL_PHRASE})\b(?!\s+(?:strap|bracelet|bezel|gold|steel))")
CONDITION = re.compile(r"\b(unworn|like new|excellent condition|very good condition|good condition|fair condition)\b")


def normalize_brand(brand):
    """One spelling per brand, so 'JLC' and 'Jaeger-LeCoultre' match."""
    key = normalize(brand)
    return normalize(ALIASES.get(key, key))


def normalize_reference(value, brand):
    """One spelling per reference number, or None if it does not look like one."""
    value = (value or "").strip().upper()
    if not re.fullmatch(REFERENCE_TOKEN, value) or len(re.findall(r"\d", value)) < 3:
        return None
    if brand == "rolex":
        rolex = ROLEX.fullmatch(value)
        if rolex:
            value = rolex[1]
    return value


def reference_in_title(title, brand, references):
    """The single reference number named in the title. `references` are the known ones."""
    title = (title or "").upper()
    marked = {key for token in MARKED.findall(title) if (key := normalize_reference(token, brand))}
    if marked:
        return next(iter(marked)) if len(marked) == 1 else None
    known = set()
    for token in re.findall(REFERENCE_TOKEN, title):
        key = normalize_reference(token, brand)
        # three digits without "Ref" are usually a model or movement name: Seamaster 300, Cal. 321
        if (key in references and len(re.findall(r"\d", key)) >= 4
                and not re.fullmatch(r"(?:19|20)\d{2}", token)):
            known.add(key)
    keys = known
    if not keys and brand == "rolex":
        # Bare numbers are often years. The Rolex fallback accepts only six digits.
        keys = {match[1] for match in ROLEX.finditer(title) if len(re.match(r"\d+", match[1])[0]) == 6}
    return next(iter(keys)) if len(keys) == 1 else None


def reference_in_query(text, brand):
    """The single number in typed text that can only be a reference, even an unknown one."""
    keys = {key for token in re.findall(REFERENCE_TOKEN, (text or "").upper())
            if (key := normalize_reference(token, brand))
            and len(re.findall(r"\d", key)) >= 4 and not re.fullmatch(r"(?:19|20)\d{2}", token)}
    return next(iter(keys)) if len(keys) == 1 else None


def reference_in_description(description, brand):
    """The single reference number in a labelled field of the description."""
    keys = {key for token in DESCRIPTION_FIELD.findall((description or "").upper())
            if (key := normalize_reference(token, brand))}
    return next(iter(keys)) if len(keys) == 1 else None


def dial_color_in_title(title, model=""):
    title = normalize(title)
    model = normalize(model)
    if "celebration" in title.split() and (
        "oyster perpetual" in model or re.search(r"\bcelebration (?:motif|dial)\b", title)
    ):
        return "celebration"
    if "daytona" in model:
        if "reverse panda" in title:
            return "black"
        if "panda" in title.split():
            return "white"
    matches = EXPLICIT_DIAL.findall(title)
    if not matches and "oyster perpetual" in model:
        matches = OYSTER_DIAL.findall(title)
    names = {DIALS[match] for match in matches}
    return next(iter(names)) if len(names) == 1 else None


def condition_in_title(title):
    match = CONDITION.search(normalize(title))
    return match[1].removesuffix(" condition") if match else "unknown"


@dataclass(frozen=True, order=True)
class WatchIdentity:
    brand: str
    reference: str
    dial: str = ""
