"""Section-header repairs for Docling output: canonical IMRaD heading detection, rescue of
papers whose font-size hierarchy picked the wrong major headers, and cover-sheet removal.

Pure text logic with no PDF/ML dependencies, kept separate from ingestion.py so it can be
unit-tested in the lean CI environment (which does not install docling or pymupdf).
"""

import logging
import re

logger = logging.getLogger(__name__)


# --- Canonical IMRaD headings ---------------------------------------------------------
# Used to rescue papers whose font-size hierarchy picks the wrong "major" headers: BJSM
# prints a running "Review"/"Systematic review" banner in a larger font than its small-caps
# section headings, and some accepted manuscripts repeat the paper title on every page.
# In both cases Docling DID detect METHODS / RESULTS / DISCUSSION, but they were ranked minor.
_CANONICAL_HEADINGS = {
    "introduction": "introduction", "background": "introduction",
    "methods": "methods", "method": "methods", "materials and methods": "methods",
    "material and methods": "methods", "methodology": "methods", "patients and methods": "methods",
    "subjects and methods": "methods", "participants and methods": "methods",
    "results": "results", "results and discussion": "results",
    "discussion": "discussion", "conclusion": "conclusion", "conclusions": "conclusion",
    "references": "references", "bibliography": "references",
}
_CORE_SECTIONS = {"methods", "results", "discussion"}
_HEADING_NUMBER_PREFIX = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s*\|?\s*")
# An ALL-CAPS canonical heading run together with its first subsection: "RESULTS Search results"
_CAPS_HEADING_PREFIX = re.compile(
    r"^(INTRODUCTION|BACKGROUND|MATERIALS? AND METHODS|METHODOLOGY|METHODS?|RESULTS AND DISCUSSION|"
    r"RESULTS|DISCUSSION|CONCLUSIONS?|REFERENCES)\s+\S"
)


def canonical_section(text: str) -> str | None:
    """Map a header to a canonical IMRaD section key, or None."""
    stripped = _HEADING_NUMBER_PREFIX.sub("", text.strip())
    key = re.sub(r"\s+", " ", stripped).rstrip(" :.").lower()
    if key in _CANONICAL_HEADINGS:
        return _CANONICAL_HEADINGS[key]
    m = _CAPS_HEADING_PREFIX.match(stripped)
    if m:
        return _CANONICAL_HEADINGS[re.sub(r"\s+", " ", m.group(1)).lower()]
    return None


_DOMINANT_SECTION_SHARE = 0.4


def rescue_canonical_headers(
    header_texts: list[str], major_set: set[int], section_shares: list[float] | None = None,
) -> set[int]:
    """Repair a major-header set that missed the paper's IMRaD structure.

    Only acts when ALL of these hold:
      - the classified majors contain fewer than two of Methods/Results/Discussion,
      - the detected headers contain at least two of them (the structure exists), and
      - the classification shows the failure signature: at least half of the majors are
        repeated non-canonical text (a running "Review" banner, a title on every page), or one
        major section holds more than 40% of the paper's text (`section_shares`, one entry per
        header index, share of text from that header to the next major).
    Papers that already classify well, non-IMRaD papers, and papers with a legitimate non-IMRaD
    top level (multi-study papers: "Study 1 … Study 5", each with its own Methods/Results) are
    returned unchanged.

    - Each canonical heading's LAST occurrence is promoted, so structured-abstract labels
      ("Methods", "Results" inside the abstract) lose to the body headings.
    - Non-canonical majors whose text repeats (page banners, repeated titles) are demoted.
    """
    keys = [canonical_section(t) for t in header_texts]
    if len({keys[i] for i in major_set} & _CORE_SECTIONS) >= 2:
        return major_set
    if len(set(keys) & _CORE_SECTIONS) < 2:
        return major_set

    last_of: dict[str, int] = {}
    for i, k in enumerate(keys):
        if k:
            last_of[k] = i
    norm = [re.sub(r"\s+", " ", t.strip().lower()) for t in header_texts]
    counts: dict[str, int] = {}
    for n in norm:
        counts[n] = counts.get(n, 0) + 1
    repeated = {i for i in major_set if keys[i] is None and counts[norm[i]] >= 2}

    banner_majors = bool(major_set) and len(repeated) >= 0.5 * len(major_set)
    dominant = section_shares is not None and any(
        section_shares[i] > _DOMINANT_SECTION_SHARE for i in major_set
    )
    if not (banner_majors or dominant):
        return major_set

    rescued = (major_set - repeated) | set(last_of.values())
    logger.info(
        f"Canonical-heading rescue: majors had {sorted({keys[i] for i in major_set if keys[i]})}; "
        f"promoted {sorted(last_of)}, demoted {len(repeated)} repeated banner/title header(s)"
    )
    return rescued


# Repository cover-sheet labels (accepted manuscripts from institutional repositories).
_COVER_SHEET_LABEL = re.compile(
    r"^(citation for published version|document version|copyright and reuse|doi|take ?down policy|"
    r"general rights|link to publication(?: record)?|enquiries|publisher'?s? pdf.*|version)\s*:?\s*$",
    re.IGNORECASE,
)


def drop_cover_sheet(sections: list[dict]) -> list[dict]:
    """Drop repository cover-sheet sections that precede the paper's first real section."""
    out: list[dict] = []
    started = False
    for s in sections:
        label = (s["section"] or "").strip()
        if not started and _COVER_SHEET_LABEL.match(label) and len(s["text"]) < 1500:
            logger.info(f"Dropping repository cover-sheet section {label!r}")
            continue
        if re.match(r"^abstract\b", label, re.IGNORECASE) or canonical_section(label):
            started = True
        out.append(s)
    return out


TABLES_AFTER_REFERENCES = "Tables (after references)"
