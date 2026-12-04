"""Post-ingestion QA for a batch of newly ingested papers. Read-only — changes nothing.

For every manifest entry tagged with --batch it finds the ingested paper (by DOI, then
title), pulls all its chunks, and reports:

  structure   - ordered section list; too few sections; expected sections missing for
                the study type (e.g. a meta-analysis with no Methods/Results)
  labels      - suspicious section names: body-text bleed ("...[15,46]. 5. Effects"),
                duplicated header text, very long labels, likely author-name headers
  text        - garbled chunks (high non-ASCII ratio, excluding harmless NBSP/dashes)
  integrity   - papers.total_chunks vs actual chunk rows; metadata vs the manifest
  junk        - (a) reference/boilerplate chunks via src.core.noise_filter in FULL mode
                    (conservative=False — the ingest-time filter is the conservative one)
                (b) table-fragment chunks: table rows / empty table markup with little
                    prose. FLAG FOR REVIEW ONLY; this script never deletes.

Output: a JSON report (per-paper findings + every flagged junk chunk's full text, for
agent/human review) and a printed summary.

Usage:
    python -m scripts.qa_new_papers --batch 2026-12-batch1 --output results/coverage/qa_batch1.json
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from src.core.noise_filter import is_noise
from src.db import get_admin_supabase

MANIFEST = Path("papers/manifest.json")

EXPECTED = {
    "meta-analysis": ["method", "result", "discussion"],
    "systematic-review": ["method", "result", "discussion"],
    "rct": ["method", "result", "discussion"],
}
HARMLESS_NON_ASCII = set(" –—‘’“”•±°×≤≥αβη²−′éüöäáíóñç")
FRONT_MATTER = re.compile(
    r"^(authors?|affiliations?|corresponding author|abbreviated title|running head|key ?words|publication details"
    r"|publication date|publisher doi|license|edited by|reviewed by|correspondence|citation)\b", re.I)
CITATION = re.compile(r"doi[:\s]*10\.\d{4}|\(\d{4}\)\s*\d+[:(]|\bet al\.\s*[A-Z]")
BACK_MATTER = re.compile(r"publisher|funding|conflict|confl ict|author contribution|acknowledg|data availability|ethics|generative ai|supplementary|abbreviation", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def table_fragment(text: str) -> tuple[bool, str]:
    """Heuristic: a chunk that is mostly table cells/markup rather than prose.

    Signals: pipe-delimited rows, a high share of numeric tokens, and few real
    sentences. Tuned to catch rows like '| Bravo et al. (1996) | Weight-bearing | 0.916 ± 0.154 |'
    and empty '| - |' markup while sparing prose that merely cites numbers.
    """
    t = text.strip()
    if not t:
        return True, "empty"
    tokens = t.split()
    n = len(tokens)
    pipes = t.count("|")
    numeric = sum(bool(re.fullmatch(r"[-+±(]?[\d.,%]+[)%]?", tok)) for tok in tokens)
    words = re.findall(r"[A-Za-z]{3,}", t)
    sentences = len(re.findall(r"[a-z]{3,}[.!?](\s|$)", t))
    prose_ratio = len(words) / max(1, n)
    if pipes >= 8 and sentences <= 2:
        return True, f"pipe-table ({pipes} pipes, {sentences} sentences)"
    if n >= 30 and numeric / n > 0.45 and sentences <= 1:
        return True, f"numeric-table ({numeric}/{n} numeric tokens)"
    if n < 25 and prose_ratio < 0.4:
        return True, f"tiny low-prose fragment ({n} tokens)"
    return False, ""


def suspicious_label(sec: str) -> str | None:
    if len(sec) > 90:
        return "very long label"
    if re.search(r"\[\d+(,\s*\d+)*\]", sec) or re.match(r"^[a-z]", sec):
        return "body-text bleed"
    half = len(sec) // 2
    if half > 6 and _norm(sec[:half]) == _norm(sec[half:]):
        return "duplicated header"
    if re.fullmatch(r"[A-Z][a-z]+(\s[A-Z]\.?)?\s[A-Z][a-z]+(-[A-Z][a-z]+)?", sec) and not re.search(
        r"(?i)method|result|discussion|conclusion|introduction|abstract|background|summary|limitation|design|training"
        r"|analys|contribution|interest|information|point|scope|measurement|application|statement|acknowledg|supplement"
        r"|funding|competing|additional|procedure|participant|subject|protocol|outcome|search|selection|extraction", sec
    ):
        return "possible author-name header"
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", nargs="+", required=True, help="manifest batch tag(s)")
    ap.add_argument("--files", nargs="*", help="only these manifest filenames (e.g. re-ingested papers)")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    sb = get_admin_supabase()
    entries = [e for e in json.loads(MANIFEST.read_text()) if e.get("batch") in args.batch]
    if args.files:
        entries = [e for e in entries if e["filename"] in set(args.files)]
    papers = sb.table("papers").select("id,title,authors,year,category,license,doi,journal,study_type,total_chunks").execute().data
    by_doi = {(p.get("doi") or "").lower(): p for p in papers if p.get("doi")}
    by_title = {_norm(p["title"]): p for p in papers}

    report, junk, missing = [], [], []
    for e in entries:
        p = by_doi.get((e.get("doi") or "").lower()) or by_title.get(_norm(e["title"]))
        if not p:
            missing.append(e["filename"])
            continue
        chunks = (
            sb.table("chunks").select("id,chunk_index,section,text,token_count,page_start")
            .eq("paper_id", p["id"]).order("chunk_index").execute().data
        )
        sections = list(dict.fromkeys(c["section"] for c in chunks if c["section"]))
        issues = []
        if len(chunks) != (p["total_chunks"] or 0):
            issues.append(f"total_chunks {p['total_chunks']} != {len(chunks)} rows")
        content_secs = [s for s in sections if not BACK_MATTER.search(s) and not re.search(r"(?i)reference", s)]
        if len(content_secs) < 3:
            issues.append(f"only {len(content_secs)} content sections")
        need = EXPECTED.get(e.get("study_type") or "", [])
        joined = " ".join(sections).lower()
        miss = [k for k in need if k not in joined]
        if miss:
            issues.append(f"missing expected sections: {miss}")
        for s in sections:
            why = suspicious_label(s)
            if why:
                issues.append(f"label '{s[:70]}': {why}")
        garbled = []
        for c in chunks:
            odd = sum(1 for ch in c["text"] if ord(ch) > 127 and ch not in HARMLESS_NON_ASCII)
            if odd > 0.05 * max(1, len(c["text"])):
                garbled.append(c["chunk_index"])
        if garbled:
            issues.append(f"garbled chunks: {garbled}")
        for field in ("authors", "year", "category", "license"):
            if str(p.get(field)) != str(e.get(field)):
                issues.append(f"metadata {field}: db={p.get(field)!r} manifest={e.get(field)!r}")
        # junk
        n_ref = n_tab = 0
        for c in chunks:
            noise, reason = is_noise(c["text"], c["section"], c["chunk_index"], conservative=False)
            if not noise and FRONT_MATTER.match((c["section"] or "").strip()):
                noise, reason = True, f"front-matter label '{c['section']}'"
            # Recall backstop (added after the batch-1 sweep found 26 reference/back-matter
            # chunks is_noise missed: numbered "1. Surname X" lists, "Surname, X. (Year)."
            # styles, Frontiers publisher's-note spill). Flag for REVIEW only.
            if not noise:
                sec = (c["section"] or "").lower()
                cites = len(CITATION.findall(c["text"]))
                if "reference" in sec or BACK_MATTER.search(sec):
                    noise, reason = True, f"back-matter/reference label '{c['section']}' ({cites} citation marks)"
                elif cites >= 6:
                    noise, reason = True, f"citation-dense ({cites} citation marks)"
            tab, treason = table_fragment(c["text"])
            if noise or tab:
                kind = "reference/boilerplate" if noise else "table-fragment"
                n_ref += noise
                n_tab += (tab and not noise)
                junk.append({"paper": f"{p['authors']} {p['year']}", "paper_id": p["id"], "chunk_id": c["id"],
                             "chunk_index": c["chunk_index"], "section": c["section"], "kind": kind,
                             "reason": reason if noise else treason, "text": c["text"]})
        report.append({"filename": e["filename"], "paper": f"{p['authors']} {p['year']}", "paper_id": p["id"],
                       "title": p["title"], "study_type": e.get("study_type"), "chunks": len(chunks),
                       "sections": sections, "issues": issues, "junk_ref": n_ref, "junk_table": n_tab})

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"batch": args.batch, "files": args.files, "papers": report, "missing": missing, "junk": junk}, indent=1))

    total = sum(r["chunks"] for r in report)
    print(f"{len(report)} papers QA'd, {len(missing)} not found in DB {missing}")
    print(f"{total} chunks; junk flagged: {sum(r['junk_ref'] for r in report)} reference/boilerplate, "
          f"{sum(r['junk_table'] for r in report)} table-fragment")
    kinds = Counter(i.split(":")[0].split(" '")[0] for r in report for i in r["issues"])
    print("issue types:", dict(kinds))
    for r in report:
        if r["issues"]:
            print(f"\n{r['paper']} ({r['filename']}, {r['chunks']} chunks, {r['study_type']})")
            for i in r["issues"]:
                print("   -", i)


if __name__ == "__main__":
    main()
