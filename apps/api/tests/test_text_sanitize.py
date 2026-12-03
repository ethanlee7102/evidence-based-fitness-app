"""Offline tests for ingestion text sanitizing (runs in the CI `-m "not eval"` gate)."""

from src.core.text_sanitize import clean_extracted_text


def test_strips_nul_bytes():
    assert clean_extracted_text("Protein\x00 intake\x00") == "Protein intake"


def test_leaves_normal_text_unchanged():
    s = "Muscle thickness increased 4.6% (±1.2) — p < 0.05 [12]"
    assert clean_extracted_text(s) == s


def test_empty_and_only_nul():
    assert clean_extracted_text("") == ""
    assert clean_extracted_text("\x00\x00") == ""
