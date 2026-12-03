"""Offline tests for the ingestion header repairs (runs in the CI `-m "not eval"` gate).

Header lists below are the real Docling outputs for the papers that motivated each rule.
"""

from src.core.ingestion import (
    _TABLES_AFTER_REFERENCES,
    _canonical_section,
    _drop_cover_sheet,
    _rescue_canonical_headers,
)


# --- _canonical_section -------------------------------------------------------------

def test_canonical_plain_and_numbered():
    assert _canonical_section("Methods") == "methods"
    assert _canonical_section("2. Materials and Methods") == "methods"
    assert _canonical_section("3 | RESULTS") == "results"
    assert _canonical_section("4.  Discussion") == "discussion"
    assert _canonical_section("CONCLUSIONS") == "conclusion"
    assert _canonical_section("References:") == "references"


def test_canonical_caps_heading_run_into_subsection():
    # BJSM: small-caps major heading merged with the first subsection title
    assert _canonical_section("RESULTS Search results") == "results"


def test_canonical_rejects_non_section_text():
    assert _canonical_section("Search methods") is None          # a subsection, not "Methods"
    assert _canonical_section("Results of the Search") is None   # mixed case, not a caps heading
    assert _canonical_section("Review") is None
    assert _canonical_section("Methodological considerations") is None


# --- _rescue_canonical_headers ------------------------------------------------------

MORRISSEY_2021 = [  # BJSM: running "Review" banner won the font-size grouping
    "Correspondence to", "Management of plantar heel pain: a best practice guide", "ABSTRACT",
    "BACKGROUND", "METHODS", "Review", "Search methods", "Data synthesis",
    "RESULTS Search results", "Quality assessment", "DISCUSSION", "Review",
    "Strengths and limitations", "REFERENCES", "Review",
]


def test_rescue_bjsm_banner():
    majors = {5, 11, 14}  # the three "Review" banners
    out = _rescue_canonical_headers(MORRISSEY_2021, majors)
    texts = {MORRISSEY_2021[i] for i in out}
    assert "Review" not in texts
    assert {"RESULTS Search results", "DISCUSSION", "REFERENCES", "METHODS"} <= texts
    assert "Search methods" not in texts and "Strengths and limitations" not in texts


OJA_2017 = [  # accepted manuscript: repeated title won; abstract has its own Methods/Results
    "Associations of specific types of sports and exercise", "Other authors:",
    "Associations of specific types of sports and exercise", "ABSTRACT Background/Aim",
    "Methods", "Results", "Conclusions", "BACKGROUND", "METHODS", "Sample", "RESULTS",
    "All-cause mortality", "DISCUSSION", "CONCLUSIONS", "REFERENCES", "Key messages:",
]


def test_rescue_prefers_body_over_structured_abstract():
    out = _rescue_canonical_headers(OJA_2017, {0, 2, 10})
    assert 4 not in out and 5 not in out and 6 not in out   # abstract's Methods/Results/Conclusions
    assert {8, 10, 12, 13, 14} <= out                        # body METHODS..REFERENCES
    assert 0 not in out and 2 not in out                     # repeated title demoted


def test_rescue_leaves_well_classified_paper_alone():
    headers = ["Abstract", "1. Introduction", "2. Methods", "2.1 Participants", "3. Results", "4. Discussion"]
    majors = {1, 2, 4, 5}
    assert _rescue_canonical_headers(headers, majors) == majors


def test_rescue_leaves_multi_study_paper_alone():
    # Frontiers multi-study paper: "Study N" top level, each study with its own Methods/Results.
    # No banner majors, no dominant section -> the top level is legitimate.
    headers = ["INTRODUCTION", "OVERVIEW OF STUDIES", "Study 1-The Minimum Effect", "Materials and Methods",
               "Results", "Discussion", "Study 2-Meaningfulness", "Materials and Methods", "Results",
               "Discussion", "General Discussion", "CONCLUSIONS", "REFERENCES"]
    majors = {0, 1, 2, 6, 10, 11, 12}
    shares = [0.03, 0.02, 0.3, 0, 0, 0, 0.3, 0, 0, 0, 0.1, 0.02, 0.15]
    assert _rescue_canonical_headers(headers, majors, shares) == majors


def test_rescue_ignores_repeated_subsections():
    # Boukhris 2026: subsection names repeat ("Physiological measures" x2) but they are a minority
    # of a large, evenly spread major set -> not the banner signature.
    headers = ["Abstract", "INTRODUCTION", "MATERIALS AND METHODS", "Search", "Eligibility", "Risk of bias",
               "Normal sleep", "Physiological measures", "Partial sleep deprivation", "Physiological measures",
               "DISCUSSION", "REFERENCES"]
    majors = {0, 3, 4, 5, 6, 7, 8, 9}
    shares = [0.02, 0, 0, 0.1, 0.1, 0.1, 0.15, 0.1, 0.15, 0.1, 0, 0]
    assert _rescue_canonical_headers(headers, majors, shares) == majors


def test_rescue_triggers_on_dominant_section():
    # Cureus 2023: one "Review" major holds 70% of the text; METHODS/RESULTS/DISCUSSION were minor.
    headers = ["Abstract", "Introduction And Background", "Review", "Methods", "RESULTS", "Discussion",
               "Conclusions", "References"]
    majors = {0, 1, 2, 6, 7}
    shares = [0.02, 0.05, 0.70, 0, 0, 0, 0.01, 0.18]
    out = _rescue_canonical_headers(headers, majors, shares)
    assert {3, 4, 5} <= out


def test_rescue_leaves_non_imrad_review_alone():
    headers = ["Abstract", "Introduction", "Creatine and the brain", "Caffeine", "Conclusion"]
    majors = {0, 1, 2, 3, 4}
    assert _rescue_canonical_headers(headers, majors) == majors


# --- _drop_cover_sheet ----------------------------------------------------------------

def _sec(label, text="x"):
    return {"section": label, "text": text, "page_map": [(0, 1)]}


def test_drops_leading_repository_cover_sheet():
    secs = [_sec(None, "Research Archive"), _sec("Citation for published version:"), _sec("DOI:"),
            _sec("Document Version:"), _sec("Copyright and Reuse:"), _sec("Abstract"), _sec("Introduction")]
    assert [s["section"] for s in _drop_cover_sheet(secs)] == [None, "Abstract", "Introduction"]


def test_keeps_cover_like_labels_after_paper_starts():
    secs = [_sec("Abstract"), _sec("Methods"), _sec("DOI:")]
    assert [s["section"] for s in _drop_cover_sheet(secs)] == ["Abstract", "Methods", "DOI:"]


def test_tables_after_references_label_is_not_canonical():
    # the synthetic label must not be mistaken for References by later passes
    assert _canonical_section(_TABLES_AFTER_REFERENCES) is None
