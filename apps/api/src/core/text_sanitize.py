"""Pure text sanitizers for ingestion. No PDF/DB/network deps, so they unit-test in CI."""


def clean_extracted_text(text: str) -> str:
    """Remove characters Postgres `text` cannot store.

    Some PDFs yield NUL bytes (U+0000) from their font encoding; Postgres rejects them on
    insert (error 22P05), which rolled back whole papers during the Dec 2026 corpus
    expansion. Apply per extracted block, BEFORE section text is assembled, so page_map
    character offsets stay aligned with the text they index.
    """
    return text.replace("\x00", "")
