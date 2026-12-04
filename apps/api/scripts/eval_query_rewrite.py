"""Offline A/B test of a single-turn query rewriter on the production retrieval stack.

Arms (all top-5 after Voyage rerank + score-gated per-paper cap, same as production):
  A  original   — fetch 150 with the question, rerank against the question (today's path)
  B  fused      — fetch 150 with the question AND 150 with the rewrite, reciprocal-rank-fuse,
                  keep the RRF top-150, rerank against the ORIGINAL question
  C  replace    — fetch 150 with the rewrite, rerank against the rewrite
  D  rank-both  — B's fused pool, each chunk scored max(vs question, vs rewrite), each score
                  min-max normalized over the pool first                             (extend)
  E  joint      — B's fused pool, reranked against "question + rewrite" as one query (extend)
  F  rank-RRF   — B's fused pool, RRF of the two rerank orderings (vs question, vs rewrite) (extend)

Voyage rerank scores are pointwise, so A and B share one rerank call over the union of the two
pools (scored against the original); C needs a second call. Relevance is then judged by an LLM
against the ORIGINAL question, blind to arm (chunks shuffled, deduplicated across arms).

Subcommands:
  retrieve  rewrite (Claude Haiku 5.5, thinking disabled) + pools + rerank -> arms JSON
  judge     grade every unique (question, chunk) 0-3 -> judged JSON
  extend    add arms D (max of scores vs question and vs rewrite) and E (rerank vs question+rewrite)
            on the same fused pool, reusing the saved rewrites; then re-run judge (new chunks only)
  report    nDCG@5 / P@5 / paired win-loss + Wilcoxon, split by question kind

Usage:
  python -m scripts.eval_query_rewrite retrieve --questions tests/eval/heldout_real_questions.json \
      --output results/rewrite/arms.json [--n 5]
  python -m scripts.eval_query_rewrite judge --input results/rewrite/arms.json \
      --output results/rewrite/judged.json [--model claude-sonnet-5-5]
  python -m scripts.eval_query_rewrite report --input results/rewrite/judged.json
"""

import argparse
import asyncio
import json
import math
import random
import statistics
import time
from datetime import datetime
from pathlib import Path

import httpx

from src.core.query_rewriter import REWRITE_SCHEMA, REWRITE_SYSTEM  # the shipped prompt
from src.core.reranker import _get_reranker, apply_score_gated_cap
from src.core.retrieval import retrieve_chunks
from src.schema.rag import ChunkResponse
from src.utils.config import config

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
REWRITE_MODEL = "claude-haiku-5-5"
RRF_K = 60
FETCH = 150
NO_FLOOR = -1.0

# USD per million tokens (Anthropic list prices, 2026-12).
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}


JUDGE_SYSTEM = (
    "You grade how useful retrieved passages from research papers are for answering a gym-goer's "
    "question. Judge each passage on its own, against the question exactly as asked.\n"
    "Grades:\n"
    "3 = directly answers the question or a central part of it with evidence\n"
    "2 = relevant evidence an answer would use, but partial or indirect\n"
    "1 = same general topic, but would not help answer this question\n"
    "0 = unrelated, or only boilerplate (references, funding, author info)\n"
    "Grade every passage id given."
)

_http = httpx.AsyncClient(timeout=120.0)


async def _anthropic(payload: dict) -> dict:
    for attempt in range(5):
        r = await _http.post(
            ANTHROPIC_URL,
            headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": ANTHROPIC_VERSION,
                     "content-type": "application/json"},
            json=payload,
        )
        if r.status_code == 200:
            return r.json()
        if r.status_code in (429, 500, 502, 503, 529) and attempt < 4:
            await asyncio.sleep(2 ** (attempt + 1))
            continue
        raise RuntimeError(f"Anthropic {r.status_code}: {r.text[:300]}")
    raise AssertionError


def _text(data: dict) -> str:
    return "".join(b["text"] for b in data.get("content", []) if b.get("type") == "text").strip()


# ---------------------------------------------------------------- retrieve

async def _rewrite(q: str) -> dict:
    t0 = time.perf_counter()
    data = await _anthropic({
        "model": REWRITE_MODEL, "max_tokens": 200, "system": REWRITE_SYSTEM,
        "thinking": {"type": "disabled"},
        "output_config": {"format": {"type": "json_schema", "schema": REWRITE_SCHEMA}},
        "messages": [{"role": "user", "content": q}],
    })
    return {"text": json.loads(_text(data))["query"].strip(), "ms": round((time.perf_counter() - t0) * 1000),
            "in_tok": data["usage"]["input_tokens"], "out_tok": data["usage"]["output_tokens"]}




def _rrf(*lists: list[ChunkResponse]) -> list[str]:
    score: dict[str, float] = {}
    for lst in lists:
        for rank, c in enumerate(lst):
            score[c.chunk_id] = score.get(c.chunk_id, 0.0) + 1.0 / (RRF_K + rank + 1)
    return sorted(score, key=score.get, reverse=True)


def _minmax(xs: list[float]) -> list[float]:
    lo, hi = min(xs), max(xs)
    return [(x - lo) / ((hi - lo) or 1e-9) for x in xs]


def _top5(pool: list[ChunkResponse], scores: dict[str, float]) -> list[ChunkResponse]:
    scored = sorted((c.model_copy(update={"rerank_score": scores[c.chunk_id]}) for c in pool),
                    key=lambda c: c.rerank_score, reverse=True)
    return apply_score_gated_cap(scored, cap=config.RERANK_PER_PAPER_CAP, margin=config.RERANK_CAP_MARGIN,
                                 top_n=config.RERANK_TOP_N, normalize=config.RERANK_CAP_NORMALIZE)


async def _fetch(query: str) -> list[ChunkResponse]:
    res = await retrieve_chunks(query=query, top_k=FETCH, similarity_threshold=NO_FLOOR,
                                ef_search=config.RERANK_EF_SEARCH)
    return res.chunks


async def _one(q: dict, sem: asyncio.Semaphore) -> dict:
    async with sem:
        for attempt in range(3):
            try:
                rw = await _rewrite(q["question"])
                pool_o, pool_r = await asyncio.gather(_fetch(q["question"]), _fetch(rw["text"]))
                by_id = {c.chunk_id: c for c in pool_o + pool_r}
                union = list(by_id.values())
                reranker = _get_reranker()
                s_union = await reranker.ascore(q["question"], [c.chunk_text for c in union])
                s_rw = await reranker.ascore(rw["text"], [c.chunk_text for c in pool_r])
                break
            except Exception as e:  # transient API errors: back off and retry
                if attempt == 2:
                    return {**q, "error": f"{type(e).__name__}: {e}"[:400]}
                await asyncio.sleep(2 ** (attempt + 2))
    so = {c.chunk_id: s for c, s in zip(union, s_union, strict=True)}
    sr = {c.chunk_id: s for c, s in zip(pool_r, s_rw, strict=True)}
    fused = [by_id[i] for i in _rrf(pool_o, pool_r)[:FETCH]]
    orig_ids = {c.chunk_id for c in pool_o}
    arms = {"A": _top5(pool_o, so), "B": _top5(fused, so), "C": _top5(pool_r, sr)}
    chunks = {}
    for lst in arms.values():
        for c in lst:
            chunks[c.chunk_id] = {"paper": f"{c.authors} {c.year}", "title": c.title,
                                  "section": c.section, "text": c.chunk_text}
    return {
        **q,
        "rewrite": rw,
        "pool_overlap": len(orig_ids & {c.chunk_id for c in pool_r}),
        "rerank_docs": len(union) + len(pool_r),
        "fused_from_rewrite_only": sum(1 for c in fused if c.chunk_id not in orig_ids),
        "arms": {k: [{"chunk_id": c.chunk_id, "rerank": round(c.rerank_score, 4),
                      "rewrite_only": c.chunk_id not in orig_ids} for c in v] for k, v in arms.items()},
        "chunks": chunks,
    }


async def cmd_retrieve(args) -> None:
    qs = json.loads(args.questions.read_text())
    if args.n:
        random.seed(7)
        qs = random.sample(qs, args.n)
    sem = asyncio.Semaphore(args.concurrency)
    done = 0

    async def tracked(q):
        nonlocal done
        r = await _one(q, sem)
        done += 1
        if done % 10 == 0 or done == len(qs):
            print(f"  {done}/{len(qs)}", flush=True)
        return r

    results = await asyncio.gather(*(tracked(q) for q in qs))
    ok = [r for r in results if "error" not in r]
    rw_in = sum(r["rewrite"]["in_tok"] for r in ok)
    rw_out = sum(r["rewrite"]["out_tok"] for r in ok)
    pi, po = PRICES[REWRITE_MODEL]
    meta = {
        "created": datetime.now().isoformat(timespec="seconds"), "source": str(args.questions),
        "n": len(results), "errors": len(results) - len(ok), "rewrite_model": REWRITE_MODEL,
        "rerank_model": config.RERANK_MODEL, "embedding_model": config.EMBEDDING_MODEL, "fetch": FETCH,
        "rewrite_tokens": {"in": rw_in, "out": rw_out}, "rewrite_cost_usd": round((rw_in * pi + rw_out * po) / 1e6, 4),
        "rerank_docs": sum(r["rerank_docs"] for r in ok),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"metadata": meta, "results": results}, indent=1))
    ms = sorted(r["rewrite"]["ms"] for r in ok)
    print(f"retrieved {len(ok)} ({meta['errors']} errors) -> {args.output}")
    if ms:
        print(f"rewrite latency p50 {statistics.median(ms)}ms p95 {ms[int(0.95 * (len(ms) - 1))]}ms; "
              f"cost ${meta['rewrite_cost_usd']}; mean pool overlap {statistics.mean(r['pool_overlap'] for r in ok):.0f}/150")
    for r in errs if (errs := [r for r in results if "error" in r]) else []:
        print(f"  ERROR {r['id']}: {r['error'][:200]}")


# ---------------------------------------------------------------- extend (rank with both)

async def _extend_one(r: dict, sem: asyncio.Semaphore) -> dict:
    """Arms D/E on the same fused pool as B, reusing the saved rewrite (no new Haiku call).
    D = max(score vs question, score vs rewrite); E = one rerank against question + rewrite."""
    q, rw = r["question"], r["rewrite"]["text"]
    async with sem:
        for attempt in range(3):
            try:
                pool_o, pool_r = await asyncio.gather(_fetch(q), _fetch(rw))
                by_id = {c.chunk_id: c for c in pool_o + pool_r}
                fused = [by_id[i] for i in _rrf(pool_o, pool_r)[:FETCH]]
                texts = [c.chunk_text for c in fused]
                reranker = _get_reranker()
                s_o = await reranker.ascore(q, texts)
                s_r = await reranker.ascore(rw, texts)
                s_e = await reranker.ascore(f"{q}\n\n{rw}", texts)
                break
            except Exception as e:
                if attempt == 2:
                    return {**r, "extend_error": f"{type(e).__name__}: {e}"[:400]}
                await asyncio.sleep(2 ** (attempt + 2))
    ids = [c.chunk_id for c in fused]
    orig_ids = {c.chunk_id for c in pool_o}
    so = dict(zip(ids, s_o, strict=True))
    # Scores against the short rewrite run systematically higher than against the casual
    # question, so a raw max collapses to the rewrite's ranking. Min-max each score list over
    # the pool first, so each query's own best chunk maps to 1.0.
    no, nr = _minmax(s_o), _minmax(s_r)
    sd = {i: max(a, b) for i, a, b in zip(ids, no, nr, strict=True)}
    se = dict(zip(ids, s_e, strict=True))
    # F: reciprocal-rank fusion of the two rerank orderings (scale-free).
    rank_o = {i: k for k, i in enumerate(sorted(ids, key=so.get, reverse=True))}
    sr_ = dict(zip(ids, s_r, strict=True))
    rank_r = {i: k for k, i in enumerate(sorted(ids, key=sr_.get, reverse=True))}
    sf = {i: 1 / (RRF_K + rank_o[i] + 1) + 1 / (RRF_K + rank_r[i] + 1) for i in ids}
    new_arms = {"D": _top5(fused, sd), "E": _top5(fused, se), "F": _top5(fused, sf)}
    b_now = [c.chunk_id for c in _top5(fused, so)]
    out = {**r, "arms": dict(r["arms"]), "chunks": dict(r["chunks"]),
           "b_reproduced": b_now == [c["chunk_id"] for c in r["arms"]["B"]]}
    for k, lst in new_arms.items():
        out["arms"][k] = [{"chunk_id": c.chunk_id, "rerank": round(c.rerank_score, 4),
                           "rewrite_only": c.chunk_id not in orig_ids} for c in lst]
        for c in lst:
            out["chunks"].setdefault(c.chunk_id, {"paper": f"{c.authors} {c.year}", "title": c.title,
                                                  "section": c.section, "text": c.chunk_text})
    return out


async def cmd_extend(args) -> None:
    d = json.loads(args.input.read_text())
    sem = asyncio.Semaphore(args.concurrency)
    rows = [r for r in d["results"] if "error" not in r]
    done = 0

    async def tracked(r):
        nonlocal done
        x = await _extend_one(r, sem)
        done += 1
        if done % 25 == 0 or done == len(rows):
            print(f"  {done}/{len(rows)}", flush=True)
        return x

    out = await asyncio.gather(*(tracked(r) for r in rows))
    d["results"] = list(out)
    args.output.write_text(json.dumps(d, indent=1))
    ok = [r for r in out if "extend_error" not in r]
    new = sum(1 for r in ok for cid in r["chunks"] if cid not in r.get("grades", {}))
    print(f"extended {len(ok)} ({len(out) - len(ok)} errors) -> {args.output}; "
          f"B reproduced exactly for {sum(r['b_reproduced'] for r in ok)}/{len(ok)}; "
          f"{new} new chunks to judge")


# ---------------------------------------------------------------- scores (log once, fuse offline)

# Voyage rerank-3 follows instructions given as plain text in the query (no separate field).
RERANK_INSTRUCTION = (
    "The query is a casual message from a gym-goer. Rank passages by how directly they give "
    "research evidence on the underlying training, nutrition or physiology question; ignore "
    "emotional and personal wording."
)

# Query strings every candidate is scored against. Keys are stable: offline arms refer to them.
SCORE_QUERIES = {
    "q": lambda q, rw: q,
    "rw": lambda q, rw: rw,
    "qrw": lambda q, rw: f"{q}\n\n{rw}",
    "iq": lambda q, rw: f"Instruction: {RERANK_INSTRUCTION}\nQuery: {q}",
    "iqrw": lambda q, rw: f"Instruction: {RERANK_INSTRUCTION}\nQuery: {q}\n\n{rw}",
}


def _variants(q: dict) -> list[tuple[str, str]]:
    """(variant, text): the condensed question always; the original post too when it differs."""
    out = [("condensed", q["question"])]
    if q.get("condensed") and q.get("original") and q["original"].strip() != q["question"].strip():
        out.append(("original", q["original"]))
    return out


async def _scores_one(q: dict, variant: str, text: str, sem: asyncio.Semaphore) -> tuple[dict, dict]:
    """Rewrite + both pools + score the UNION against every SCORE_QUERIES string.
    Returns (row, chunk metadata by id). Candidate order: pool_o rank, then rewrite-only."""
    async with sem:
        for attempt in range(3):
            try:
                rw = await _rewrite(text)
                pool_o, pool_r = await asyncio.gather(_fetch(text), _fetch(rw["text"]))
                by_id = {c.chunk_id: c for c in pool_o + pool_r}
                # Every arm ranks either pool_o or the fused top-150, so rewrite-only chunks
                # outside the fused pool are never used: skip them (~20% fewer rerank tokens).
                fused_ids = _rrf(pool_o, pool_r)[:FETCH]
                o_ids = {c.chunk_id for c in pool_o}
                union = pool_o + [by_id[i] for i in fused_ids if i not in o_ids]
                docs = [c.chunk_text for c in union]
                reranker = _get_reranker()
                t0 = time.perf_counter()
                scored = {}
                for key, build in SCORE_QUERIES.items():
                    scored[key] = await reranker.ascore(build(text, rw["text"]), docs)
                rerank_ms = round((time.perf_counter() - t0) * 1000 / len(SCORE_QUERIES))
                break
            except Exception as e:
                if attempt == 2:
                    return {"id": q["id"], "variant": variant, "error": f"{type(e).__name__}: {e}"[:400]}, {}
                await asyncio.sleep(2 ** (attempt + 2))
    rank_o = {c.chunk_id: i for i, c in enumerate(pool_o)}
    rank_r = {c.chunk_id: i for i, c in enumerate(pool_r)}
    fused_rank = {cid: i for i, cid in enumerate(fused_ids)}
    cands = [{"chunk_id": c.chunk_id, "rank_o": rank_o.get(c.chunk_id), "rank_r": rank_r.get(c.chunk_id),
              "rank_fused": fused_rank.get(c.chunk_id),
              **{k: round(v[i], 5) for k, v in scored.items()}} for i, c in enumerate(union)]
    meta = {c.chunk_id: {"paper_id": c.paper_id, "paper": f"{c.authors} {c.year}", "title": c.title,
                         "section": c.section, "text": c.chunk_text, "token_count": c.token_count}
            for c in union}
    row = {"id": q["id"], "variant": variant, "style": q.get("style"), "source": q.get("source"),
           "topic": q.get("topic"), "question": text, "rewrite": rw, "rerank_ms_per_call": rerank_ms,
           "pool_overlap": len(rank_o.keys() & rank_r.keys()), "candidates": cands}
    return row, meta


async def cmd_scores(args) -> None:
    qs = json.loads(args.questions.read_text())
    if args.n:
        random.seed(7)
        qs = random.sample(qs, args.n)
    jobs = [(q, v, t) for q in qs for v, t in _variants(q) if args.variants in ("all", v)]
    # Resume: rows already in the output (without error) are kept and skipped.
    d = json.loads(args.output.read_text()) if args.output.exists() else {"metadata": {}, "chunks": {}, "results": []}
    d["results"] = [r for r in d["results"] if "error" not in r]
    have = {(r["id"], r["variant"]) for r in d["results"]}
    todo = [j for j in jobs if (j[0]["id"], j[1]) not in have]
    print(f"{len(jobs)} question texts; {len(have)} already scored; {len(todo)} to go", flush=True)
    sem = asyncio.Semaphore(args.concurrency)
    lock = asyncio.Lock()
    done = 0

    def save():
        ok = d["results"]
        rw_in = sum(r["rewrite"]["in_tok"] for r in ok)
        rw_out = sum(r["rewrite"]["out_tok"] for r in ok)
        pi, po = PRICES[REWRITE_MODEL]
        # Billed rerank tokens ~= per call (query tokens + doc tokens) per doc; query tokens
        # approximated at 1.3 tokens/word. Chunk token_count comes from ingestion.
        rr_tok = 0
        for r in ok:
            doc_tok = sum(d["chunks"][c["chunk_id"]].get("token_count") or 0 for c in r["candidates"])
            for build in SCORE_QUERIES.values():
                qtok = int(1.3 * len(build(r["question"], r["rewrite"]["text"]).split()))
                rr_tok += doc_tok + qtok * len(r["candidates"])
        d["metadata"] = {
            "updated": datetime.now().isoformat(timespec="seconds"), "source": str(args.questions),
            "n_rows": len(ok), "rewrite_model": REWRITE_MODEL, "rerank_model": config.RERANK_MODEL,
            "embedding_model": config.EMBEDDING_MODEL, "fetch": FETCH, "score_queries": list(SCORE_QUERIES),
            "rerank_instruction": RERANK_INSTRUCTION, "rewrite_system": REWRITE_SYSTEM,
            "rewrite_tokens": {"in": rw_in, "out": rw_out},
            "rewrite_cost_usd": round((rw_in * pi + rw_out * po) / 1e6, 4),
            "rerank_tokens_est": rr_tok,
        }
        tmp = args.output.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(args.output)

    async def tracked(job):
        nonlocal done
        row, meta = await _scores_one(*job, sem)
        async with lock:
            done += 1
            if "error" in row:
                print(f"  ERROR {row['id']}/{row['variant']}: {row['error'][:200]}", flush=True)
            else:
                d["results"].append(row)
                d["chunks"].update(meta)
            if done % 20 == 0 or done == len(todo):
                save()
                print(f"  {done}/{len(todo)}  rerank tokens so far ~{d['metadata']['rerank_tokens_est'] / 1e6:.1f}M",
                      flush=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.gather(*(tracked(j) for j in todo))
    save()
    ok = d["results"]
    ms = sorted(r["rewrite"]["ms"] for r in ok)
    print(f"scored {len(ok)}/{len(jobs)} -> {args.output}; rewrite ${d['metadata']['rewrite_cost_usd']}, "
          f"rerank ~{d['metadata']['rerank_tokens_est'] / 1e6:.1f}M tokens")
    if ms:
        rr = sorted(r["rerank_ms_per_call"] for r in ok)
        print(f"rewrite latency p50 {statistics.median(ms)}ms p95 {ms[int(0.95 * (len(ms) - 1))]}ms; "
              f"rerank call p50 {statistics.median(rr)}ms; mean candidates "
              f"{statistics.mean(len(r['candidates']) for r in ok):.0f}")


# ---------------------------------------------------------------- arms (offline, from logged scores)

BLEND_WEIGHTS = [round(i / 10, 1) for i in range(11)]  # weight on the question's score


def _arm_specs() -> dict[str, tuple[str, object]]:
    """arm -> (pool, scorer). pool: 'o' = question's own 150, 'f' = RRF-fused top-150.
    scorer: a SCORE_QUERIES key, or ('blend', w) = w*minmax(q) + (1-w)*minmax(rw) over the pool."""
    specs = {"A": ("o", "q"), "E": ("f", "qrw"), "I": ("o", "iq"), "IE": ("f", "iqrw")}
    for w in BLEND_WEIGHTS:
        specs[f"W{w:.1f}"] = ("f", ("blend", w))
    return specs


def _arm_top5(cands: list[dict], chunks: dict, pool: str, scorer) -> list[str]:
    from types import SimpleNamespace

    key = "rank_o" if pool == "o" else "rank_fused"
    members = [c for c in cands if c[key] is not None]
    if isinstance(scorer, tuple):
        w = scorer[1]
        nq, nr = _minmax([c["q"] for c in members]), _minmax([c["rw"] for c in members])
        scores = [w * a + (1 - w) * b for a, b in zip(nq, nr, strict=True)]
    else:
        scores = [c[scorer] for c in members]
    objs = sorted((SimpleNamespace(chunk_id=c["chunk_id"], paper_id=chunks[c["chunk_id"]]["paper_id"],
                                   rerank_score=s) for c, s in zip(members, scores, strict=True)),
                  key=lambda o: o.rerank_score, reverse=True)
    kept = apply_score_gated_cap(objs, cap=config.RERANK_PER_PAPER_CAP, margin=config.RERANK_CAP_MARGIN,
                                 top_n=config.RERANK_TOP_N, normalize=config.RERANK_CAP_NORMALIZE)
    return [o.chunk_id for o in kept]


def cmd_arms(args) -> None:
    """Build every arm's top-5 from a scores file, in the judged-file layout `report` reads,
    and write blind judging shards (one question per entry, all its arms' chunks shuffled)."""
    d = json.loads(args.input.read_text())
    specs = _arm_specs()
    rows = []
    for r in d["results"]:
        o_ids = {c["chunk_id"] for c in r["candidates"] if c["rank_o"] is not None}
        arms = {a: [{"chunk_id": cid, "rewrite_only": cid not in o_ids}
                    for cid in _arm_top5(r["candidates"], d["chunks"], *spec)] for a, spec in specs.items()}
        ids = {c["chunk_id"] for lst in arms.values() for c in lst}
        rows.append({k: r[k] for k in ("id", "variant", "style", "source", "topic", "question", "rewrite")}
                    | {"kind": r["style"], "arms": arms,
                       "chunks": {cid: {k: d["chunks"][cid][k] for k in ("paper", "title", "section", "text")}
                                  for cid in ids}})
    out = {"metadata": {**d["metadata"], "arms": {a: [s[0], s[1] if isinstance(s[1], str) else list(s[1])]
                                                  for a, s in specs.items()}}, "results": rows}
    args.output.write_text(json.dumps(out, indent=1))
    n_chunks = sum(len(r["chunks"]) for r in rows)
    print(f"{len(rows)} rows, {len(specs)} arms -> {args.output}; {n_chunks} (question, chunk) pairs to judge "
          f"({n_chunks / len(rows):.1f}/question)")
    if args.shards:
        args.shards.mkdir(parents=True, exist_ok=True)
        per = math.ceil(len(rows) / args.n_shards)
        for s in range(args.n_shards):
            part = rows[s * per:(s + 1) * per]
            entries = []
            for r in part:
                ids = sorted(r["chunks"])
                random.Random(f"{r['id']}/{r['variant']}").shuffle(ids)  # blind, deterministic
                entries.append({"key": f"{r['id']}/{r['variant']}", "question": r["question"],
                                "passages": [{"pid": i + 1, "title": r["chunks"][cid]["title"],
                                              "paper": r["chunks"][cid]["paper"], "text": r["chunks"][cid]["text"]}
                                             for i, cid in enumerate(ids)],
                                "_pid_to_chunk": {i + 1: cid for i, cid in enumerate(ids)}})
            # The key file maps passage numbers back to chunks; graders only see the shard.
            (args.shards / f"shard_{s:02d}.json").write_text(json.dumps(
                [{k: v for k, v in e.items() if not k.startswith("_")} for e in entries], indent=1))
            # Plain-text view for subagent graders (easier to read in parts than long JSON lines).
            (args.shards / f"shard_{s:02d}.txt").write_text("\n\n".join(
                f"=== QUESTION {e['key']} ===\n{e['question']}\n\n" + "\n\n".join(
                    f"--- passage {p['pid']} --- {p['title']} ({p['paper']})\n{p['text']}" for p in e["passages"])
                for e in entries) + "\n")
            (args.shards / f"shard_{s:02d}.key.json").write_text(json.dumps(
                {e["key"]: e["_pid_to_chunk"] for e in entries}))
        print(f"wrote {args.n_shards} shards to {args.shards}")


def cmd_merge_grades(args) -> None:
    """Fold subagent grade files (shard_NN.grades.json: {key: {pid: grade}}) into the arms file."""
    d = json.loads(args.input.read_text())
    grades: dict[str, dict[str, int]] = {}
    missing = 0
    for keyf in sorted(args.shards.glob("shard_*.key.json")):
        gf = keyf.with_name(keyf.name.replace(".key.json", ".grades.json"))
        if not gf.exists():
            print(f"  no grades for {keyf.name}")
            continue
        keymap, g = json.loads(keyf.read_text()), json.loads(gf.read_text())
        for key, pid_to_chunk in keymap.items():
            got = g.get(key, {})
            for pid, cid in pid_to_chunk.items():
                v = got.get(str(pid))
                if v not in (0, 1, 2, 3):
                    missing += 1
                    continue
                grades.setdefault(key, {})[cid] = v
    for r in d["results"]:
        if (key := f"{r['id']}/{r['variant']}") in grades:
            r["grades"] = grades[key]
    args.output.write_text(json.dumps(d, indent=1))
    print(f"graded {sum('grades' in r for r in d['results'])}/{len(d['results'])} rows; "
          f"{missing} passages missing a valid grade -> {args.output}")


# ---------------------------------------------------------------- judge

GRADE_SCHEMA = {
    "type": "object",
    "properties": {"grades": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "grade": {"type": "integer", "enum": [0, 1, 2, 3]}},
        "required": ["id", "grade"], "additionalProperties": False}}},
    "required": ["grades"], "additionalProperties": False,
}


async def _judge_one(r: dict, model: str, effort: str, sem: asyncio.Semaphore) -> dict:
    """Grade the row's chunks that have no grade yet (all of them on a first pass)."""
    prev = r.get("grades", {})
    ids = [cid for cid in r["chunks"] if cid not in prev]
    random.Random(r["id"]).shuffle(ids)  # blind + deterministic order, no arm information
    passages = "\n\n".join(
        f"<passage id=\"{i + 1}\">\n{r['chunks'][cid]['title']} ({r['chunks'][cid]['paper']})\n"
        f"{r['chunks'][cid]['text']}\n</passage>" for i, cid in enumerate(ids))
    prompt = f"<question>\n{r['question']}\n</question>\n\n{passages}"
    async with sem:
        try:
            data = await _anthropic({
                "model": model, "max_tokens": 8000, "system": JUDGE_SYSTEM,
                "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": GRADE_SCHEMA}},
                "messages": [{"role": "user", "content": prompt}],
            })
        except Exception as e:
            return {**r, "judge_error": str(e)[:300]}
    grades = {g["id"]: g["grade"] for g in json.loads(_text(data))["grades"]}
    missing = [i + 1 for i in range(len(ids)) if i + 1 not in grades]
    old_u = r.get("judge_usage", {})
    usage = {k: old_u.get(k, 0) + data["usage"][k] for k in ("input_tokens", "output_tokens")}
    return {**r, "grades": {**prev, **{cid: grades.get(i + 1) for i, cid in enumerate(ids)}},
            "judge_usage": usage, "judge_missing": r.get("judge_missing", []) + missing}


async def cmd_judge(args) -> None:
    d = json.loads(args.input.read_text())
    rows = [r for r in d["results"] if "error" not in r]
    # Resume / extend: only rows with ungraded chunks are sent, and only those chunks.
    need = lambda r: any(cid not in r.get("grades", {}) for cid in r["chunks"])  # noqa: E731
    done = [r for r in rows if not need(r)]
    todo = [{k: v for k, v in r.items() if k != "judge_error"} for r in rows if need(r)]
    print(f"judging {len(todo)} rows ({len(done)} fully graded)", flush=True)
    sem = asyncio.Semaphore(args.concurrency)
    before = sum(r.get("judge_usage", {}).get("input_tokens", 0) for r in todo), \
        sum(r.get("judge_usage", {}).get("output_tokens", 0) for r in todo)
    judged = list(await asyncio.gather(*(_judge_one(r, args.model, args.effort, sem) for r in todo)))
    out = done + judged
    pi, po = PRICES[args.model]
    tin = sum(r["judge_usage"]["input_tokens"] for r in out if "judge_usage" in r)
    tout = sum(r["judge_usage"]["output_tokens"] for r in out if "judge_usage" in r)
    run_in = sum(r.get("judge_usage", {}).get("input_tokens", 0) for r in judged) - before[0]
    run_out = sum(r.get("judge_usage", {}).get("output_tokens", 0) for r in judged) - before[1]
    d["metadata"]["judge"] = {"model": args.model, "effort": args.effort, "tokens": {"in": tin, "out": tout},
                              "cost_usd": round((tin * pi + tout * po) / 1e6, 4),
                              "this_run_cost_usd": round((run_in * pi + run_out * po) / 1e6, 4),
                              "errors": sum(1 for r in out if "judge_error" in r)}
    order = {r["id"]: i for i, r in enumerate(d["results"])}
    d["results"] = sorted(out, key=lambda r: order[r["id"]])
    args.output.write_text(json.dumps(d, indent=1))
    print(f"judged {len(out)} -> {args.output}; {d['metadata']['judge']}")


# ---------------------------------------------------------------- report

def _dcg(gains: list[float]) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def _metrics(r: dict, arm: str) -> dict:
    g = r["grades"]
    gains = [g.get(c["chunk_id"]) or 0 for c in r["arms"][arm]]
    ideal = _dcg(sorted((v or 0 for v in g.values()), reverse=True)[:5])
    return {"ndcg": _dcg(gains) / ideal if ideal else 0.0,
            "p5": sum(x >= 2 for x in gains) / 5, "hit3": float(any(x == 3 for x in gains))}


def cmd_report(args) -> None:
    from scipy.stats import wilcoxon

    d = json.loads(args.input.read_text())
    rows = [r for r in d["results"] if "grades" in r]
    arms = [a for a in rows[0]["arms"] if all(a in r["arms"] for r in rows)]
    arms = ["A"] + [a for a in arms if a != "A"]
    blends = [a for a in arms if a.startswith("W")]
    groups = {"all": rows}
    for k in sorted({r.get("kind") for r in rows}):
        groups[f"kind={k}"] = [r for r in rows if r.get("kind") == k]
    for name, rs in groups.items():
        m = {a: [_metrics(r, a) for r in rs] for a in arms}
        if blends:
            # Weight chosen on the other folds only, so "Wcv" is an honest estimate of a tuned blend.
            folds = 5
            order = sorted(range(len(rs)), key=lambda i: random.Random(f"{rs[i]['id']}").random())
            cv, picked = [None] * len(rs), []
            for f in range(folds):
                test = set(order[f::folds])
                best = max(blends, key=lambda a: sum(m[a][i]["ndcg"] for i in range(len(rs)) if i not in test))
                picked.append(best)
                for i in test:
                    cv[i] = m[best][i]
            m["Wcv"] = cv
            print(f"\n[{name}] CV-picked blend weights per fold: {picked}")
        arms_here = arms + (["Wcv"] if blends else [])
        print(f"\n== {name} (n={len(rs)})")
        for a in arms_here:
            print(f"  {a}: nDCG@5 {statistics.mean(x['ndcg'] for x in m[a]):.3f}  "
                  f"P@5 {statistics.mean(x['p5'] for x in m[a]):.3f}  "
                  f"any-3 {statistics.mean(x['hit3'] for x in m[a]):.3f}")
        for a in arms_here[1:]:
            diff = [x["ndcg"] - y["ndcg"] for x, y in zip(m[a], m["A"], strict=True)]
            w = sum(x > 1e-9 for x in diff)
            lo = sum(x < -1e-9 for x in diff)
            p = wilcoxon(diff).pvalue if any(abs(x) > 1e-9 for x in diff) else 1.0
            print(f"  {a} vs A: wins {w} / losses {lo} / ties {len(diff) - w - lo}  "
                  f"mean dNDCG {statistics.mean(diff):+.3f}  Wilcoxon p={p:.3g}")
    rw_only = [(r["grades"].get(c["chunk_id"]) or 0) for r in rows for c in r["arms"].get("B", []) if c["rewrite_only"]]
    if rw_only:
        print(f"\nB slots filled by rewrite-only chunks: {len(rw_only)} / {5 * len(rows)}; "
              f"grade>=2: {sum(x >= 2 for x in rw_only)} ({sum(x >= 2 for x in rw_only) / len(rw_only):.0%})")
    print(f"\nmetadata: {json.dumps(d['metadata'].get('judge'))}  rewrite cost ${d['metadata']['rewrite_cost_usd']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("retrieve")
    r.add_argument("--questions", type=Path, required=True)
    r.add_argument("--output", type=Path, required=True)
    r.add_argument("--n", type=int, help="random sample of this many questions (seed 7)")
    r.add_argument("--concurrency", type=int, default=3)
    x = sub.add_parser("extend", help="add arms D (max of both scores) and E (rerank on question+rewrite)")
    x.add_argument("--input", type=Path, required=True)
    x.add_argument("--output", type=Path, required=True)
    x.add_argument("--concurrency", type=int, default=3)
    s = sub.add_parser("scores", help="log every candidate's rerank score vs each SCORE_QUERIES string")
    s.add_argument("--questions", type=Path, required=True)
    s.add_argument("--output", type=Path, required=True, help="resumes if it exists")
    s.add_argument("--n", type=int, help="random sample of this many questions (seed 7)")
    s.add_argument("--variants", choices=["all", "condensed", "original"], default="all")
    s.add_argument("--concurrency", type=int, default=3)
    j = sub.add_parser("judge")
    j.add_argument("--input", type=Path, required=True)
    j.add_argument("--output", type=Path, required=True)
    j.add_argument("--model", default="claude-sonnet-5-5", choices=sorted(PRICES))
    j.add_argument("--effort", default="low")
    j.add_argument("--concurrency", type=int, default=4)
    a = sub.add_parser("arms", help="offline: every arm's top-5 from a scores file (+ judging shards)")
    a.add_argument("--input", type=Path, required=True)
    a.add_argument("--output", type=Path, required=True)
    a.add_argument("--shards", type=Path, help="directory for blind judging shards")
    a.add_argument("--n-shards", type=int, default=8)
    mg = sub.add_parser("merge-grades", help="fold subagent shard grades into an arms file")
    mg.add_argument("--input", type=Path, required=True)
    mg.add_argument("--shards", type=Path, required=True)
    mg.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("report")
    p.add_argument("--input", type=Path, required=True)
    args = ap.parse_args()
    sync_cmds = {"report": cmd_report, "arms": cmd_arms, "merge-grades": cmd_merge_grades}
    if args.cmd in sync_cmds:
        sync_cmds[args.cmd](args)
    else:
        cmds = {"retrieve": cmd_retrieve, "extend": cmd_extend, "scores": cmd_scores, "judge": cmd_judge}
        asyncio.run(cmds[args.cmd](args))


if __name__ == "__main__":
    main()
