"""Search a local snapshot of the corpus (for building and auditing eval cases).

Reads a snapshot made from the live DB (chunks.jsonl, papers.json, emb.npy + emb_ids.json in
--corpus, default results/eval_v3/corpus). No reranker calls: semantic search embeds the query
with Voyage (a few tokens) and ranks chunks by cosine similarity over the stored embeddings, i.e.
the same first stage as production, exact rather than approximate.

Usage (from apps/api):
  python -m scripts.search_corpus semantic "creatine and hair loss" [-k 15]
  python -m scripts.search_corpus keyword "hair loss|DHT" [-k 30] [--paper <paper_id>]
  python -m scripts.search_corpus bm25 "creatine hair loss DHT" [-k 15]   (ranked lexical search)
  python -m scripts.search_corpus pool <source:idx> [--n 150]   (an eval-v3 question's candidate pool)
  python -m scripts.search_corpus chunk <chunk_id>
  python -m scripts.search_corpus papers "<author or title substring>"
  python -m scripts.search_corpus paper-chunks <paper_id>
"""

import argparse
import asyncio
import json
import re
from pathlib import Path

import numpy as np

SNIPPET = 320

# Ranked lexical search (Okapi BM25, k1=1.2, b=0.75). The regex `keyword` mode filters but does not
# rank; this one ranks, so it can serve as an independent candidate source next to the embeddings.
_STOP = set("""a an and are as at be been but by can could did do does doing for from had has have how i if in
into is it its just me my of on or our should so than that the their them then there these they this to
too was we were what when where which while who why will with would you your im ive dont""".split())
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


class BM25:
    def __init__(self, chunks: dict, k1: float = 1.2, b: float = 0.75):
        self.ids = list(chunks)
        self.k1, self.b = k1, b
        self.tf, self.len = [], np.empty(len(self.ids), dtype=np.float32)
        df: dict[str, int] = {}
        for i, cid in enumerate(self.ids):
            counts: dict[str, int] = {}
            for t in _tokens(chunks[cid]["text"]):
                counts[t] = counts.get(t, 0) + 1
            self.tf.append(counts)
            self.len[i] = sum(counts.values())
            for t in counts:
                df[t] = df.get(t, 0) + 1
        n = len(self.ids)
        self.idf = {t: float(np.log(1 + (n - d + 0.5) / (d + 0.5))) for t, d in df.items()}
        self.avg = float(self.len.mean())
        self.postings: dict[str, list[int]] = {}
        for i, counts in enumerate(self.tf):
            for t in counts:
                self.postings.setdefault(t, []).append(i)

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        scores = np.zeros(len(self.ids), dtype=np.float32)
        for t in set(_tokens(query)):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i in self.postings[t]:
                f = self.tf[i][t]
                scores[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        top = np.argsort(-scores)[:k]
        return [(self.ids[i], float(scores[i])) for i in top if scores[i] > 0]


def _load(corpus: Path):
    papers = json.loads((corpus / "papers.json").read_text())
    chunks = {}
    with open(corpus / "chunks.jsonl") as f:
        for line in f:
            c = json.loads(line)
            chunks[c["id"]] = c
    return papers, chunks


def _label(c: dict, papers: dict) -> str:
    p = papers[c["paper_id"]]
    first_author = (p["authors"] or "").split(",")[0].strip()
    return (f"[{c['id']}] {first_author} {p['year']} | {p['category']}/{p['study_type']} | "
            f"sec: {c.get('section') or '-'} | p.{c.get('page_start') or '?'} | {p['title'][:90]}")


def _show(c: dict, papers: dict, score: float | None = None, full: bool = False) -> None:
    head = f"{score:.3f} " if score is not None else ""
    text = c["text"] if full else c["text"][:SNIPPET].replace("\n", " ")
    print(f"{head}{_label(c, papers)}\n    {text}\n")


def cmd_semantic(args, papers, chunks) -> None:
    from src.core.embedding_provider import embed_query

    emb = np.load(args.corpus / "emb.npy")
    ids = json.loads((args.corpus / "emb_ids.json").read_text())
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    q = np.asarray(asyncio.run(embed_query(args.query)), dtype=np.float32)
    q /= np.linalg.norm(q)
    sims = emb @ q
    for i in np.argsort(-sims)[: args.k]:
        _show(chunks[ids[i]], papers, float(sims[i]))


def cmd_keyword(args, papers, chunks) -> None:
    pat = re.compile(args.pattern, re.IGNORECASE)
    n = 0
    for c in chunks.values():
        if args.paper and c["paper_id"] != args.paper:
            continue
        m = pat.search(c["text"])
        if not m:
            continue
        lo = max(0, m.start() - 140)
        snippet = c["text"][lo: lo + SNIPPET].replace("\n", " ")
        print(f"{_label(c, papers)}\n    ...{snippet}...\n")
        n += 1
        if n >= args.k:
            break
    print(f"({n} shown)")


def cmd_bm25(args, papers, chunks) -> None:
    for cid, score in BM25(chunks).search(args.query, args.k):
        _show(chunks[cid], papers, score)


def cmd_pool(args, papers, chunks) -> None:
    """Show one eval-v3 question's candidate pool: production ranking (top --n of 150) then BM25-only extras."""
    pools = json.loads(Path("results/eval_v3/candidate_pools.json").read_text())
    v = pools[args.key]
    print(f"rewrite used by production: {v.get('rewrite')}\n")
    seen = set()
    print("== production pool (ranked; * = in final top-5) ==")
    top5 = set(v.get("prod_top5", []))
    for i, c in enumerate(v.get("prod_pool", [])[: args.n], 1):
        seen.add(c["id"])
        mark = "*" if c["id"] in top5 else " "
        ch = chunks[c["id"]]
        print(f"{mark}{i:3d} {_label(ch, papers)}\n      {ch['text'][: args.chars].replace(chr(10), ' ')}")
    print("\n== BM25 hits not in the production pool ==")
    for c in v.get("bm25_top", []):
        if c["id"] in seen or c["id"] in {x["id"] for x in v.get("prod_pool", [])}:
            continue
        ch = chunks[c["id"]]
        print(f"  bm25 {c['score']:.1f} {_label(ch, papers)}\n      {ch['text'][: args.chars].replace(chr(10), ' ')}")


def cmd_chunk(args, papers, chunks) -> None:
    _show(chunks[args.chunk_id], papers, full=True)


def cmd_papers(args, papers, chunks) -> None:
    needle = args.text.lower()
    counts: dict[str, int] = {}
    for c in chunks.values():
        counts[c["paper_id"]] = counts.get(c["paper_id"], 0) + 1
    for p in papers.values():
        if needle in (p["title"] or "").lower() or needle in (p["authors"] or "").lower():
            print(f"{p['id']} | {(p['authors'] or '').split(',')[0]} {p['year']} | {p['category']}/"
                  f"{p['study_type']} | {counts.get(p['id'], 0)} chunks | {p['title']}")


def cmd_paper_chunks(args, papers, chunks) -> None:
    for c in sorted((c for c in chunks.values() if c["paper_id"] == args.paper_id),
                    key=lambda c: c["chunk_index"]):
        print(f"[{c['id']}] #{c['chunk_index']} sec: {c.get('section') or '-'} | "
              f"{c['text'][:150].replace(chr(10), ' ')}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, default=Path("results/eval_v3/corpus"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("semantic")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=15)
    k = sub.add_parser("keyword")
    k.add_argument("pattern", help="case-insensitive regex")
    k.add_argument("-k", type=int, default=30)
    k.add_argument("--paper", help="restrict to one paper_id")
    b = sub.add_parser("bm25")
    b.add_argument("query")
    b.add_argument("-k", type=int, default=15)
    po = sub.add_parser("pool")
    po.add_argument("key", help="source:idx, e.g. fitness:12")
    po.add_argument("--n", type=int, default=150)
    po.add_argument("--chars", type=int, default=220)
    c = sub.add_parser("chunk")
    c.add_argument("chunk_id")
    p = sub.add_parser("papers")
    p.add_argument("text")
    pc = sub.add_parser("paper-chunks")
    pc.add_argument("paper_id")
    args = ap.parse_args()
    papers, chunks = _load(args.corpus)
    {"semantic": cmd_semantic, "keyword": cmd_keyword, "bm25": cmd_bm25, "pool": cmd_pool, "chunk": cmd_chunk, "papers": cmd_papers,
     "paper-chunks": cmd_paper_chunks}[args.cmd](args, papers, chunks)


if __name__ == "__main__":
    main()
