"""Offline tests for splitting an answer into its bottom line and details."""

import pytest

from src.core.bottom_line import split_bottom_line

DETAILS = "## Protein timing\n\nDetails here [Smith, 2020, p. 3]."


@pytest.mark.parametrize("label", [
    "**Bottom line:**", "**Bottom line**:", "Bottom line:", "**BOTTOM LINE:**",
    "  **Bottom line:**", "## Bottom line\n", "## Bottom line:", "**Bottom line:**\n",
])
def test_label_variants_split(label):
    s = split_bottom_line(f"{label} Eat enough protein; timing matters less [Smith, 2020, p. 3].\n\n{DETAILS}")
    assert s.bottom_line == "Eat enough protein; timing matters less [Smith, 2020, p. 3]."
    assert s.details == DETAILS


def test_no_label_means_no_bottom_line():
    s = split_bottom_line("Protein timing matters less than total intake.\n\nMore.")
    assert s.bottom_line is None
    assert s.details == "Protein timing matters less than total intake.\n\nMore."


def test_label_mid_answer_is_not_a_bottom_line():
    s = split_bottom_line("Intro.\n\n**Bottom line:** summary at the end.")
    assert s.bottom_line is None


def test_bottom_line_without_details():
    s = split_bottom_line("**Bottom line:** Only a summary.")
    assert s.bottom_line == "Only a summary." and s.details == ""


def test_multi_line_bottom_line_ends_at_first_blank_line():
    s = split_bottom_line("**Bottom line:** First sentence.\nSecond sentence.\n  \nDetails.")
    assert s.bottom_line == "First sentence.\nSecond sentence."
    assert s.details == "Details."


def test_label_on_its_own_line_then_a_blank_line():
    s = split_bottom_line("**Bottom line:**\n\nSummary.\n\nDetails.")
    assert s.bottom_line == "Summary." and s.details == "Details."


def test_label_alone_is_not_a_bottom_line():
    assert split_bottom_line("**Bottom line:**").bottom_line is None


@pytest.mark.parametrize("prose", [
    "Bottom lines of evidence are mixed.\n\nMore.",
    "Bottom line is that it depends.\n\nMore.",
    "**Bottom**-up approaches.\n\nMore.",
])
def test_prose_starting_with_the_words_is_not_a_label(prose):
    assert split_bottom_line(prose).bottom_line is None


def test_bold_label_without_colon_only_on_its_own_line():
    s = split_bottom_line("**Bottom line**\nEat protein.\n\nDetails.")
    assert s.bottom_line == "Eat protein." and s.details == "Details."
    assert split_bottom_line("**Bottom line** is that it depends.\n\nMore.").bottom_line is None


@pytest.mark.parametrize("answer", [
    "**Bottom line:** Eat protein.\n## Details\n- a\n- b",          # single newline, heading
    "**Bottom line:** Eat protein.\n- a\n- b",                       # single newline, list
    "**Bottom line:** Eat protein.\n1. first\n2. second",            # numbered list
    "**Bottom line:** Eat protein.\r\n\r\nDetails",                  # Windows line endings
    "**Bottom line:** Eat protein.\n\u00a0\nDetails",                 # NBSP on the blank line
    "**Bottom line:**" + " " * 40 + "Eat protein.\n\nDetails",        # lots of space after label
])
def test_summary_ends_at_format_drift(answer):
    assert split_bottom_line(answer).bottom_line == "Eat protein."


def test_overlong_summary_is_not_a_bottom_line():
    long = "**Bottom line:** " + "word " * 400 + "\n\nDetails."
    assert split_bottom_line(long).bottom_line is None


# --- streaming splitter --------------------------------------------------------------------

import random  # noqa: E402

from src.core.bottom_line import BottomLineStreamSplitter  # noqa: E402

SAMPLES = [
    "**Bottom line:** Eat enough protein [Smith, 2020, p. 3]. Timing matters less.\n\n## Details\n\nMore [A, 2021].",
    "**Bottom line**: Short.\n\nDetails.",
    "## Bottom line\n\nSummary here.\n\nDetails here.",
    "**Bottom line:**\n\nSummary on its own line.\n\nDetails.",
    "  **BOTTOM LINE:** Leading spaces.\n \nDetails after a whitespace-only line.",
    "**Bottom line:** Only a summary, no details.",
    "No label at all. Just an answer.\n\nWith paragraphs.",
    "Bottom line is that this is prose.\n\nMore prose.",
    "Short.",
    "",
    "**Bold opener** that is not the label, long enough to decide.\n\nMore.",
    "**Bottom line** is that it depends on many things.\n\nMore.",
    "**Bottom line**\nOwn-line bold label.\n\nDetails.",
    "**Bottom line:** X.\n## Details\n- a\n- b\nmore",
    "**Bottom line:** X.\r\n\r\nWindows.\r\nLines.",
    "**Bottom line:** X.\n\u00a0\nNBSP blank line.",
    "**Bottom line:**" + " " * 40 + "Spaced.\n\nDetails.",
    "**Bottom line:** Numbers.\n12.\n- a",
    "**Bottom line:** " + "word " * 400 + "\n\nToo long.",
    "**Bottom line:** " + "word " * 400,
]


def _stream(text: str, cuts: list[int]) -> tuple[str | None, str]:
    sp = BottomLineStreamSplitter()
    events = []
    prev = 0
    for c in cuts + [len(text)]:
        events += sp.feed(text[prev:c])
        prev = c
    events += sp.finish()
    kinds = [k for k, _ in events]
    bls = [t for k, t in events if k == "bottom_line"]
    assert len(bls) <= 1
    if bls:  # no data is ever sent before the bottom line
        assert kinds[0] == "bottom_line"
    return (bls[0] if bls else None), "".join(t for k, t in events if k == "data")


@pytest.mark.parametrize("text", SAMPLES)
def test_stream_split_matches_whole_answer_split_for_any_chunking(text):
    expected = split_bottom_line(text)
    rng = random.Random(7)
    chunkings = [[], list(range(1, len(text)))]  # whole, and one character at a time
    for _ in range(40):
        k = rng.randint(0, max(0, min(8, len(text) - 1)))
        chunkings.append(sorted(rng.sample(range(1, len(text)), k)) if len(text) > 1 else [])
    for cuts in chunkings:
        bl, details = _stream(text, cuts)
        assert bl == expected.bottom_line, cuts
        assert details.replace("\r", "").strip() == expected.details, cuts


def test_stream_releases_bottom_line_before_the_answer_ends():
    sp = BottomLineStreamSplitter()
    assert sp.feed("**Bottom line:** Eat protein.") == []
    assert sp.feed("\n\n## Det") == [("bottom_line", "Eat protein."), ("data", "## Det")]
    assert sp.feed("ails") == [("data", "ails")]


def test_stream_without_label_starts_streaming_early():
    sp = BottomLineStreamSplitter()
    assert sp.feed("Protein timing") == []
    out = sp.feed(" matters less than total daily intake.")
    assert out == [("data", "Protein timing matters less than total daily intake.")]


def test_flush_releases_held_text_after_an_error():
    sp = BottomLineStreamSplitter()
    assert sp.feed("**Bottom line:** Half a summ") == []
    assert sp.flush() == [("data", "**Bottom line:** Half a summ")]
    assert sp.feed("more") == [("data", "more")]


def test_stream_does_not_hold_an_overlong_summary_until_the_end():
    sp = BottomLineStreamSplitter()
    out = sp.feed("**Bottom line:** " + "word " * 300)
    assert out == [("data", "**Bottom line:** " + "word " * 300)]

