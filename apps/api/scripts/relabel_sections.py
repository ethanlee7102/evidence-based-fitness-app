"""Repair chunk section labels left behind by a missed major heading (QA step of /ingest-papers).

When ingestion misses a major heading, every following chunk inherits the previous label
("Review" x41, "RESULTS" x61). The heading text is usually still inside the chunks as its own
line ("METHODS", "RESULTS Search results"). This tool re-derives labels from those lines:

  - a chunk takes a major heading that appears in the first half of its text;
  - a heading in the second half applies from the next chunk on;
  - ONLY chunks whose current label is the given stuck label are changed — correctly labelled
    chunks (subsections, other sections) are never touched and reset the carried heading.

Always dry-run first and read the proposals: structured abstracts, tables after the reference
list and front-matter chunks need a human decision (fix those with --set).

Usage (from apps/api):
  # propose: one --paper per stuck run, "Authors|year|stuck label" (label may contain "|")
  python -m scripts.relabel_sections propose --out results/coverage/relabel_dry.json \\
      --paper "Morrissey et al.|2021|Review" --paper "Oja et al.|2017|RESULTS"
  # hand-set specific chunks: "Authors|year|first-last|new label"
  python -m scripts.relabel_sections propose --out ... --set "Oja et al.|2017|28-66|Supplementary Tables"
  # apply a (reviewed) proposal file; appends every change to the undo log
  python -m scripts.relabel_sections apply --fixes results/coverage/relabel_dry.json
  # undo the fixes in a file (restores `old`)
  python -m scripts.relabel_sections undo --fixes results/coverage/relabel_dry.json
"""

import argparse
import json
import re
from pathlib import Path

from src.db import get_admin_supabase

DEFAULT_UNDO_LOG = Path("results/coverage/batch1_section_fixes.json")  # shared undo log since batch 1

_MAJOR = {
    "introduction": "Introduction", "background": "Introduction",
    "methods": "Methods", "method": "Methods", "materials and methods": "Methods",
    "material and methods": "Methods", "methodology": "Methods", "search methods": "Methods",
    "patients and methods": "Methods",
    "results": "Results", "results and discussion": "Results and Discussion",
    "discussion": "Discussion", "conclusion": "Conclusion", "conclusions": "Conclusion",
    "references": "References", "summary": "Summary",
}
_HEAD = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*\|?\s*)?([A-Za-z ]{4,30}?)\s*$")
_CAPS = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s*\|?\s*)?(INTRODUCTION|BACKGROUND|MATERIALS? AND METHODS|PATIENTS AND METHODS|"
    r"METHODOLOGY|METHODS?|RESULTS AND DISCUSSION|RESULTS|DISCUSSION|CONCLUSIONS?|REFERENCES|SUMMARY)\b"
)


def _headings(text: str) -> list[tuple[int, str]]:
    """(char offset, canonical label) of every major-heading line in a chunk."""
    out, pos = [], 0
    for line in text.split("\n"):
        m = _HEAD.match(line)
        key = m.group(1).strip().lower() if m else None
        if key in _MAJOR:
            out.append((pos, _MAJOR[key]))
        else:
            c = _CAPS.match(line)
            if c:
                out.append((pos, _MAJOR[c.group(1).lower()]))
        pos += len(line) + 1
    return out


def _find_heading(text: str) -> tuple[str | None, str | None]:
    """(label for this chunk, label carried to the next chunk)."""
    hs = _headings(text)
    if not hs:
        return None, None
    half = max(200, len(text) // 2)
    first_half = [h for p, h in hs if p < half]
    return (first_half[0] if first_half else None), hs[-1][1]


def _paper_chunks(s, authors: str, year: int) -> list[dict]:
    p = s.table("papers").select("id").eq("authors", authors).eq("year", year).execute().data
    if len(p) != 1:
        raise SystemExit(f"expected 1 paper for {authors} {year}, found {len(p)}")
    return (s.table("chunks").select("id,chunk_index,section,text")
            .eq("paper_id", p[0]["id"]).order("chunk_index").execute().data)


def propose_stuck(s, authors: str, year: int, stuck: str) -> list[dict]:
    out, cur = [], None
    for r in _paper_chunks(s, authors, year):
        here, carry = _find_heading(r["text"])
        if here:
            cur = here
        elif (r["section"] or "") != stuck and not carry:
            cur = None
        new = cur
        if carry:
            cur = carry
        if (r["section"] or "") != stuck or not new or new == r["section"]:
            continue
        out.append({"chunk_id": r["id"], "paper": f"{authors} {year}", "chunk_index": r["chunk_index"],
                    "old": r["section"], "new": new, "heading_here": here is not None,
                    "preview": r["text"][:120].replace("\n", " / ")})
    return out


def propose_set(s, authors: str, year: int, span: str, new: str) -> list[dict]:
    lo, _, hi = span.partition("-")
    lo, hi = int(lo), int(hi or lo)
    return [{"chunk_id": r["id"], "paper": f"{authors} {year}", "chunk_index": r["chunk_index"],
             "old": r["section"], "new": new, "heading_here": False, "preview": r["text"][:120].replace("\n", " / ")}
            for r in _paper_chunks(s, authors, year) if lo <= r["chunk_index"] <= hi and r["section"] != new]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--paper", action="append", default=[], help='"Authors|year|stuck label"')
    p.add_argument("--set", action="append", default=[], help='"Authors|year|first-last|new label"')
    for name in ("apply", "undo"):
        q = sub.add_parser(name)
        q.add_argument("--fixes", type=Path, required=True)
        q.add_argument("--undo-log", type=Path, default=DEFAULT_UNDO_LOG)
    args = ap.parse_args()
    s = get_admin_supabase()

    if args.cmd == "propose":
        fixes: list[dict] = []
        for spec in args.paper:
            a, y, stuck = spec.split("|", 2)
            fixes += propose_stuck(s, a, int(y), stuck)
        for spec in args.set:
            a, y, span, new = spec.split("|", 3)
            fixes += propose_set(s, a, int(y), span, new)
        ids = [f["chunk_id"] for f in fixes]
        if len(ids) != len(set(ids)):
            raise SystemExit("a chunk is targeted twice; narrow the --paper/--set specs")
        args.out.write_text(json.dumps(fixes, indent=1, ensure_ascii=False))
        for f in fixes:
            print(f"{f['paper'][:24]:24} #{f['chunk_index']:<3} {str(f['old'])[:30]:30} -> {f['new'][:24]:24} "
                  f"{'H' if f['heading_here'] else ' '} | {f['preview'][:60]}")
        print(f"{len(fixes)} proposed -> {args.out} (review, then: apply --fixes {args.out})")
        return

    fixes = json.loads(args.fixes.read_text())
    log = json.loads(args.undo_log.read_text()) if args.undo_log.exists() else []
    for f in fixes:
        target = f["new"] if args.cmd == "apply" else f["old"]
        s.table("chunks").update({"section": target}).eq("id", f["chunk_id"]).execute()
        if args.cmd == "apply":
            log.append({k: f[k] for k in ("chunk_id", "paper", "chunk_index", "old", "new")})
    if args.cmd == "apply":
        args.undo_log.write_text(json.dumps(log, indent=1, ensure_ascii=False))
    print(f"{len(fixes)} {'applied' if args.cmd == 'apply' else 'reverted'}; undo log has {len(log)} entries")


if __name__ == "__main__":
    main()
