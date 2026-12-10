"""Shared text clean-up and phrase matching."""

import re
import unicodedata


def normalize(text):
    """Lowercase, no accents, punctuation to single spaces ('&' is kept)."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9&]+", " ", plain.lower()).strip()


def find_phrase(text, phrases):
    """Earliest whole-word phrase in normalized text; the longest wins a tie.

    `phrases` maps normalized phrase to the value returned.
    """
    padded = f" {text} "
    hits = [(padded.find(f" {p} "), -len(p), p) for p in phrases if p and f" {p} " in padded]
    return phrases[min(hits)[2]] if hits else None
