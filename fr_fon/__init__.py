"""Traducteur Français → Fon (fɔ̀ngbè) — hybride règles (nombres/dates) + LLM (Gemini)."""
from .translator import FrToFonTranslator, build_inverted_index, build_fr_anchors
from .rules import detect_and_mask, fr_to_int
from .numbers import convert, fr_number, normalize_fon
from .dates import MONTHS, fon_date_phrase, canonical_month
from .srt import parse_srt, translate_srt, build_review

__all__ = [
    "FrToFonTranslator", "build_inverted_index", "build_fr_anchors",
    "detect_and_mask", "fr_to_int", "convert", "fr_number", "normalize_fon",
    "MONTHS", "fon_date_phrase", "canonical_month",
    "parse_srt", "translate_srt", "build_review",
]
__version__ = "1.0.0"
