"""Passage-selection trials on frozen retrieval pools (eval v3, step 2).

The ranking gap: for ~82% of v3 facts a supporting chunk is in the reranked candidate
pool (150), but only ~58% reach the generator's 10 passages. This harness tries new ways
of choosing those 10 from the SAME pool, without re-running retrieval or generation:

  - per-ask reranking: split the question into its separate asks, score the pool against
    each ask, and fill the slots across asks (round-robin or max-score);
  - an LLM relevance check: Haiku reads the top candidates and says which ones state
    something that answers which ask; select by ask coverage (SetR-style).

Scored with the free gold metric (a supporting chunk among the selected 10), paired per
case against the shipped selection. Every paid call (Voyage scores, Haiku asks/relevance)
is cached under results/eval_v3/selection/, so `eval` re-runs for free.

Caveat: gold was hole-filled only for chunks the shipped run put in its top 10. A new
selection that picks never-judged chunks is under-credited; `eval` reports how many
selected chunks are unjudged. Hole-fill a variant before trusting a close call.

Usage (from apps/api, venv). Tune on half A only; half B is held out (protocol).
  python -m scripts.selection_trial pool-stats --half A               # free: gold rank in pool
  python -m scripts.selection_trial asks --half A                     # Haiku: question -> asks
  python -m scripts.selection_trial score --half A --asks haiku       # Voyage: pool vs q/rewrite/asks
  python -m scripts.selection_trial relevance --half A --asks haiku --depth 30
  python -m scripts.selection_trial eval --half A --asks haiku        # free: all variants
"""

import argparse
import asyncio
import json
import logging
import time
from collections import Counter
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("selection_trial")
# DEBUG on the provider: generate_structured logs its token usage only at DEBUG.
logging.getLogger("src.core.anthropic_provider").setLevel(logging.DEBUG)

DIR = Path("results/eval_v3/selection")
FIXTURE = Path("results/rag_outputs_fixture_v3_shipped.json")
DATASET = Path("tests/eval/test_dataset_v3.json")
SPLIT = Path("results/eval_v3/split.json")
CORPUS = Path("results/eval_v3/corpus/chunks.jsonl")

TOP_N = 10
CAP = 3
CAP_MARGIN = 0.15
Q_WEIGHT = 0.7  # QUERY_REWRITE_WEIGHT

# ---------------------------------------------------------------- data


def load_cases(half: str) -> list[dict]:
    """Dataset cases of a half (A / B / all), joined with their fixture record."""
    ds = {c["id"]: c for c in json.loads(DATASET.read_text())}
    fx = {c["id"]: c for c in json.loads(FIXTURE.read_text())["cases"]}
    ids = sorted(ds) if half == "all" else json.loads(SPLIT.read_text())[half]
    out = []
    for cid in ids:
        c = dict(ds[cid])
        f = fx[cid]
        c["pool"] = f["candidate_ids"]
        c["shipped_top"] = [x["chunk_id"] for x in f["chunks"]]
        c["retrieval_rewrite"] = f.get("retrieval_rewrite")
        out.append(c)
    return out


_corpus: dict[str, dict] | None = None


def corpus() -> dict[str, dict]:
    global _corpus
    if _corpus is None:
        _corpus = {}
        with CORPUS.open() as fh:
            for line in fh:
                r = json.loads(line)
                _corpus[r["id"]] = r
    return _corpus


def read_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
    tmp.replace(path)


def asks_for(case: dict, source: str) -> list[str]:
    """The case's asks: annotated (oracle) or Haiku-decomposed (cached)."""
    if source == "oracle":
        return list(case.get("asks") or [case["question"]])
    cache = read_json(DIR / f"asks_{source}.json", {})
    if case["id"] not in cache:
        raise SystemExit(f"no {source} asks for {case['id']}: run `asks` first")
    return cache[case["id"]]["asks"]


# ---------------------------------------------------------------- gold metric


def fact_hits(case: dict, selected: list[str]) -> list[bool]:
    sel = set(selected)
    return [bool(set(f["supporting_chunk_ids"]) & sel) for f in case["expected_facts"]]


def unjudged(case: dict, selected: list[str]) -> int:
    judged = set(case.get("rejected_chunk_ids") or [])
    for f in case["expected_facts"]:
        judged |= set(f["supporting_chunk_ids"])
    return sum(cid not in judged for cid in selected)


# ---------------------------------------------------------------- pool stats (free)


def cmd_pool_stats(args) -> None:
    cases = load_cases(args.half)
    cuts = [10, 20, 30, 40, 50, 100, 150]
    n = 0
    hit = 0
    within = Counter()
    for c in cases:
        pos = {cid: i for i, cid in enumerate(c["pool"])}
        top = set(c["shipped_top"])
        for f in c["expected_facts"]:
            n += 1
            g = set(f["supporting_chunk_ids"])
            hit += bool(g & top)
            r = min((pos[x] for x in g if x in pos), default=None)
            for k in cuts:
                within[k] += r is not None and r < k
    print(f"half {args.half}: {len(cases)} cases, {n} facts")
    print(f"  shipped top-{TOP_N} gold hit: {100 * hit / n:.1f}%")
    for k in cuts:
        print(f"  gold within pool rank < {k:>3}: {100 * within[k] / n:.1f}%")


# ---------------------------------------------------------------- asks (Haiku)

ASKS_SYSTEM = (
    "You split questions from gym-goers into their separate asks, for searching a library "
    "of exercise-science and sports-nutrition research papers.\n"
    "Rules:\n"
    "- Return 1-4 asks in the `asks` field; most questions have 1 or 2. Only split when the "
    "user really asks about different things (e.g. 'is X good, and how much should I do?'). "
    "Do not split one ask into sub-topics, and do not add asks the user did not make.\n"
    "- Each ask is a standalone search query of 6-20 words in research terms: translate gym "
    "slang (e.g. 'gains' -> muscle hypertrophy and strength; 'cut' -> energy deficit), keep "
    "personal details only when they change the research question (older adults, women, "
    "beginners, an injury), and state the general principle a personal situation depends on.\n"
    "- Order asks by importance to the user, main ask first.\n"
    "- Do not answer, and do not invent facts, numbers or findings."
)

ASKS_SCHEMA = {
    "type": "object",
    "properties": {"asks": {"type": "array", "items": {"type": "string"}}},
    "required": ["asks"],
    "additionalProperties": False,
}


async def _run_asks(cases: list[dict], name: str, model: str) -> None:
    from src.core import anthropic_provider

    path = DIR / f"asks_{name}.json"
    cache = read_json(path, {})
    todo = [c for c in cases if c["id"] not in cache]
    sem = asyncio.Semaphore(8)
    chars = 0

    async def one(c):
        nonlocal chars
        async with sem:
            out = await anthropic_provider.generate_structured(
                prompt=c["question"], schema=ASKS_SCHEMA, system=ASKS_SYSTEM,
                max_tokens=400, model=model,
            )
        asks = [a.strip() for a in out["asks"] if a.strip()][:4] or [c["question"]]
        chars += len(ASKS_SYSTEM) + len(c["question"]) + sum(map(len, asks))
        cache[c["id"]] = {"asks": asks}
        write_json(path, cache)

    await asyncio.gather(*(one(c) for c in todo))
    print(f"asks_{name}: {len(todo)} new, {len(cache)} cached; ~{chars / 4 / 1e3:.0f}k tokens")
    print("asks per case:", dict(Counter(len(cache[c["id"]]["asks"]) for c in cases)))


def cmd_asks(args) -> None:
    asyncio.run(_run_asks(load_cases(args.half), args.name, args.model))


# ---------------------------------------------------------------- scores (Voyage)


async def _run_scores(cases: list[dict], source: str) -> None:
    from src.core.reranker import _get_reranker
    from src.utils.config import config

    if config.RERANK_PROVIDER.lower() != "voyage":
        raise SystemExit("RERANK_PROVIDER must be voyage")
    rr = _get_reranker()
    path = DIR / "scores.json"
    cache = read_json(path, {})
    jobs = []
    for c in cases:
        per = cache.setdefault(c["id"], {})
        queries = [c["question"]]
        if c.get("retrieval_rewrite"):
            queries.append(c["retrieval_rewrite"])
        queries += asks_for(c, source)
        for q in dict.fromkeys(queries):
            if q not in per:
                jobs.append((c, q))
    sem = asyncio.Semaphore(2)
    tokens = 0
    lock = asyncio.Lock()

    async def one(c, q):
        nonlocal tokens
        texts = [corpus()[cid]["text"] for cid in c["pool"]]
        async with sem:
            # rerank-3 allows 2M tokens/min (~23 pool-sized calls): on a 429 that outlasts the
            # reranker's own retries, wait out the minute and try again.
            for attempt in range(5):
                try:
                    scores = await rr.ascore(q, texts)
                    break
                except RuntimeError as e:
                    if "429" not in str(e) or attempt == 4:
                        raise
                    logger.warning("rerank TPM limit; waiting 65s")
                    await asyncio.sleep(65)
        async with lock:
            cache[c["id"]][q] = scores
            tokens += (sum(map(len, texts)) + len(q) * len(texts)) // 4
            write_json(path, cache)

    await asyncio.gather(*(one(c, q) for c, q in jobs))
    print(f"scores: {len(jobs)} rerank calls, ~{tokens / 1e6:.1f}M tokens "
          f"(~${tokens / 1e6 * 0.05:.2f} at rerank-3 $0.05/M)")


def cmd_score(args) -> None:
    asyncio.run(_run_scores(load_cases(args.half), args.asks))


def pool_scores(case: dict, query: str) -> list[float]:
    s = read_json_cached(DIR / "scores.json").get(case["id"], {}).get(query)
    if s is None:
        raise SystemExit(f"no scores for {case['id']} / {query[:50]!r}: run `score`")
    return s


_json_cache: dict[Path, object] = {}


def read_json_cached(path: Path):
    if path not in _json_cache:
        _json_cache[path] = read_json(path, {})
    return _json_cache[path]


# ---------------------------------------------------------------- selection strategies


def _minmax(xs: list[float]) -> list[float]:
    lo, hi = min(xs), max(xs)
    return [0.0] * len(xs) if hi - lo < 1e-12 else [(x - lo) / (hi - lo) for x in xs]


def baseline_scores(case: dict) -> list[float]:
    """The shipped ranking: 0.7 * minmax(question) + 0.3 * minmax(rewrite)."""
    q = _minmax(pool_scores(case, case["question"]))
    if not case.get("retrieval_rewrite"):
        return q
    rw = _minmax(pool_scores(case, case["retrieval_rewrite"]))
    return [Q_WEIGHT * a + (1 - Q_WEIGHT) * b for a, b in zip(q, rw, strict=True)]


def _paper(cid: str) -> str:
    return corpus()[cid]["paper_id"]


def gated_cap(ids: list[str], scores: dict[str, float], top_n: int = TOP_N) -> list[str]:
    """reranker.apply_score_gated_cap (normalized margin) on plain ids."""
    from types import SimpleNamespace

    from src.core.reranker import apply_score_gated_cap

    order = sorted(ids, key=lambda i: scores[i], reverse=True)
    chunks = [SimpleNamespace(chunk_id=i, paper_id=_paper(i), rerank_score=scores[i]) for i in order]
    kept = apply_score_gated_cap(chunks, cap=CAP, margin=CAP_MARGIN, top_n=top_n, normalize=True)
    return [k.chunk_id for k in kept]


def select_baseline(case: dict) -> list[str]:
    s = dict(zip(case["pool"], baseline_scores(case), strict=True))
    return gated_cap(case["pool"], s)


def ask_rankings(case: dict, asks: list[str], ask_weight: float) -> list[list[str]]:
    """Per ask: pool ids by ask_weight * minmax(ask) + (1 - ask_weight) * baseline blend."""
    base = baseline_scores(case)
    out = []
    for a in asks:
        s = _minmax(pool_scores(case, a))
        mixed = [ask_weight * x + (1 - ask_weight) * b for x, b in zip(s, base, strict=True)]
        out.append([cid for _, cid in sorted(zip(mixed, case["pool"], strict=True), reverse=True)])
    return out


def round_robin(rankings: list[list[str]], top_n: int = TOP_N, cap: int = CAP,
                first: list[str] | None = None) -> list[str]:
    """Take the next unused chunk from each ranking in turn (hard per-paper cap)."""
    picked: list[str] = list(first or [])
    per_paper = Counter(_paper(c) for c in picked)
    ptr = [0] * len(rankings)
    while len(picked) < top_n:
        progressed = False
        for i, r in enumerate(rankings):
            while ptr[i] < len(r):
                cid = r[ptr[i]]
                ptr[i] += 1
                if cid in picked or per_paper[_paper(cid)] >= cap:
                    continue
                picked.append(cid)
                per_paper[_paper(cid)] += 1
                progressed = True
                break
            if len(picked) >= top_n:
                break
        if not progressed:
            break
    return picked


def select_rr(case: dict, asks: list[str], ask_weight: float) -> list[str]:
    if len(asks) <= 1:
        return select_baseline(case)
    return round_robin(ask_rankings(case, asks, ask_weight))


def select_max(case: dict, asks: list[str], ask_weight: float) -> list[str]:
    """One ranking: each chunk's best score over the asks (blended with the baseline)."""
    base = baseline_scores(case)
    best = list(base)
    for a in asks:
        s = _minmax(pool_scores(case, a))
        for i, (x, b) in enumerate(zip(s, base, strict=True)):
            best[i] = max(best[i], ask_weight * x + (1 - ask_weight) * b)
    return gated_cap(case["pool"], dict(zip(case["pool"], best, strict=True)))


# ---------------------------------------------------------------- relevance check (Haiku)

REL_SYSTEM = (
    "You check which research passages can answer a gym-goer's question.\n"
    "You get the question, its numbered asks, and numbered passages from research papers. "
    "For each ask, list the passages that STATE something that helps answer that ask: a "
    "finding, number, recommendation or conclusion on that topic, for a population close "
    "enough to apply. Leave out passages that only mention the topic in passing, describe "
    "methods without results, or are about something else. A passage may serve several "
    "asks. An empty list for an ask is a fine answer when no passage helps.\n"
    "Return `asks`: one entry per ask, in order, with `ask` (its number) and `passages` "
    "(passage numbers, most useful first)."
)

REL_SCHEMA = {
    "type": "object",
    "properties": {
        "asks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ask": {"type": "integer"},
                    "passages": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["ask", "passages"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["asks"],
    "additionalProperties": False,
}


def rel_candidates(case: dict, asks: list[str], depth: int, ask_weight: float,
                   mode: str = "mixed") -> list[str]:
    """Up to `depth` candidates: interleave the baseline order with each ask's ranking
    (mode 'mixed'), or just the baseline order's top `depth` (mode 'base')."""
    if mode == "base":
        return _base_order(case)[:depth]
    base = sorted(case["pool"], key=dict(zip(case["pool"], baseline_scores(case), strict=True)).get,
                  reverse=True)
    lists = [base] + (ask_rankings(case, asks, ask_weight) if len(asks) > 1 else [])
    out: list[str] = []
    ptr = [0] * len(lists)
    while len(out) < depth and any(p < len(lst) for p, lst in zip(ptr, lists, strict=True)):
        for i, lst in enumerate(lists):
            while ptr[i] < len(lst) and lst[ptr[i]] in out:
                ptr[i] += 1
            if ptr[i] < len(lst) and len(out) < depth:
                out.append(lst[ptr[i]])
                ptr[i] += 1
    return out


GRADED_SYSTEM = (
    "You grade research passages for answering a gym-goer's question. Be strict: most "
    "passages that mention the topic do NOT answer it.\n"
    "You get the question, its numbered asks, and numbered passages from research papers. "
    "For each passage that helps with an ask, give one entry per (passage, ask) with a score:\n"
    "3 = the passage itself states a result, number, recommendation or conclusion that "
    "directly answers the ask, for the same or a close enough population.\n"
    "2 = it states a relevant result, but only for part of the ask, or for a clearly "
    "different population or setting.\n"
    "1 = on topic but states no answer: background, methods, a table row whose meaning "
    "needs a missing header, or a citation of another study without its result.\n"
    "Leave out passages that do not help an ask at all (score 0).\n"
    "For scores 2 and 3, `quote` must copy the single sentence (or table row) of the passage "
    "that states the answer, word for word, at most 40 words. For score 1, `quote` is empty. "
    "If you cannot find such a sentence, the score is 1 at most."
)

GRADED_SCHEMA = {
    "type": "object",
    "properties": {
        "grades": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "passage": {"type": "integer"},
                    "ask": {"type": "integer"},
                    "score": {"type": "integer", "enum": [1, 2, 3]},
                    "quote": {"type": "string"},
                },
                "required": ["passage", "ask", "score", "quote"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["grades"],
    "additionalProperties": False,
}


def _rel_prompt(case: dict, asks: list[str], cands: list[str]) -> str:
    lines = [f"Question: {case['question']}", "", "Asks:"]
    lines += [f"{i + 1}. {a}" for i, a in enumerate(asks)]
    lines += ["", "Passages:"]
    for i, cid in enumerate(cands):
        r = corpus()[cid]
        lines.append(f"[{i + 1}] (section: {r.get('section') or 'n/a'})\n{r['text']}\n")
    return "\n".join(lines)


def rel_key(asks: str, depth: int, model: str, graded: bool = False, effort: str | None = None) -> str:
    key = f"rel_{asks}_d{depth}_{model.replace('claude-', '')}"
    if graded:
        key = key.replace("rel_", "rel_graded_", 1) + f"_{effort or 'nothink'}"
    return key


def _norm(s: str) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in s).split())


async def _run_graded(cases: list[dict], args) -> None:
    """Graded relevance: per (passage, ask) a 1-3 score + the answering sentence quoted."""
    from src.core import anthropic_provider

    key = rel_key(args.asks, args.depth, args.model, True, args.effort)
    if args.candidates != "mixed":
        key += f"_c{args.candidates}"
    path = DIR / f"{key}.json"
    cache = read_json(path, {})
    todo = [c for c in cases if c["id"] not in cache]
    sem = asyncio.Semaphore(6)

    async def one(c):
        asks = asks_for(c, args.asks)
        cands = rel_candidates(c, asks, args.depth, args.ask_weight, args.candidates)
        prompt = _rel_prompt(c, asks, cands)
        async with sem:
            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    if args.effort:
                        raw = await anthropic_provider.generate(
                            prompt=prompt, system=GRADED_SYSTEM, max_tokens=16000,
                            model=args.model, effort=args.effort, json_schema=GRADED_SCHEMA,
                        )
                        out = json.loads(raw)
                    else:
                        out = await anthropic_provider.generate_structured(
                            prompt=prompt, schema=GRADED_SCHEMA, system=GRADED_SYSTEM,
                            max_tokens=4000, model=args.model,
                        )
                    break
                except Exception as e:  # noqa: BLE001 - retry, then record the failure
                    logger.warning(f"{c['id']} graded attempt {attempt + 1}: {e}")
            else:
                return
        grades = []
        for g in out["grades"]:
            p, k = g["passage"] - 1, g["ask"] - 1
            if not (0 <= p < len(cands) and 0 <= k < len(asks)):
                continue
            cid = cands[p]
            quote_ok = bool(g["quote"]) and _norm(g["quote"]) in _norm(corpus()[cid]["text"])
            grades.append({"chunk_id": cid, "ask": k, "score": g["score"],
                           "quote": g["quote"], "quote_found": quote_ok})
        cache[c["id"]] = {"asks": asks, "candidates": cands, "graded": grades,
                          "time_s": round(time.perf_counter() - t0, 2), "attempts": attempt + 1,
                          "prompt_chars": len(GRADED_SYSTEM) + len(prompt)}
        write_json(path, cache)

    await asyncio.gather(*(one(c) for c in todo))
    print(f"{path.name}: {len(todo)} new, {len(cache)} cached")


async def _run_relevance(cases: list[dict], args) -> None:
    from src.core import anthropic_provider

    if args.graded:
        return await _run_graded(cases, args)
    path = DIR / f"{rel_key(args.asks, args.depth, args.model)}.json"
    cache = read_json(path, {})
    todo = [c for c in cases if c["id"] not in cache]
    sem = asyncio.Semaphore(6)
    chars = 0

    async def one(c):
        nonlocal chars
        asks = asks_for(c, args.asks)
        cands = rel_candidates(c, asks, args.depth, args.ask_weight)
        prompt = _rel_prompt(c, asks, cands)
        async with sem:
            for attempt in range(3):
                try:
                    out = await anthropic_provider.generate_structured(
                        prompt=prompt, schema=REL_SCHEMA, system=REL_SYSTEM,
                        max_tokens=1500, model=args.model,
                    )
                    break
                except Exception as e:  # noqa: BLE001 - retry, then record the failure
                    logger.warning(f"{c['id']} relevance attempt {attempt + 1}: {e}")
            else:
                return
        per_ask = [[] for _ in asks]
        for item in out["asks"]:
            k = item["ask"] - 1
            if 0 <= k < len(asks):
                per_ask[k] = [cands[p - 1] for p in item["passages"] if 1 <= p <= len(cands)]
        chars += len(REL_SYSTEM) + len(prompt)
        cache[c["id"]] = {"asks": asks, "candidates": cands, "per_ask": per_ask}
        write_json(path, cache)

    await asyncio.gather(*(one(c) for c in todo))
    print(f"{path.name}: {len(todo)} new, {len(cache)} cached; ~{chars / 4 / 1e6:.2f}M input tokens")


def cmd_relevance(args) -> None:
    asyncio.run(_run_relevance(load_cases(args.half), args))


def _base_order(case: dict) -> list[str]:
    return sorted(case["pool"], key=dict(zip(case["pool"], baseline_scores(case), strict=True)).get,
                  reverse=True)


def select_relevance(case: dict, rel: dict, fill: str, min_score: int = 2) -> list[str]:
    """Round-robin over asks through the chunks Haiku marked as answering them, then fill the
    remaining slots from the baseline order (fill='base') or not.

    Yes/no runs: per ask in Haiku's order. Graded runs: score-3 chunks first (round-robin over
    asks, baseline order within a score), then score-2 down to `min_score`."""
    if "graded" in rel:
        rank = {cid: i for i, cid in enumerate(_base_order(case))}
        picked: list[str] = []
        for s in range(3, min_score - 1, -1):
            per_ask = []
            for k in range(len(rel["asks"])):
                ids = {g["chunk_id"] for g in rel["graded"] if g["ask"] == k and g["score"] == s}
                if ids:
                    per_ask.append(sorted(ids, key=rank.get))
            if per_ask:
                picked = round_robin(per_ask, first=picked)
    else:
        per_ask = [lst for lst in rel["per_ask"] if lst]
        picked = round_robin(per_ask) if per_ask else []
    if fill == "base" and len(picked) < TOP_N:
        picked = round_robin([_base_order(case)], first=picked)
    return picked


# ---------------------------------------------------------------- hole filling (free)

HOLES = Path("results/eval_v3/holes")


def _trial_variants(case: dict, asks: str, ask_weight: float) -> dict[str, list[str]]:
    """The selections whose unjudged chunks get judged: per-ask rr/max + every cached relevance run."""
    a = asks_for(case, asks)
    out = {"rr": select_rr(case, a, ask_weight), "max": select_max(case, a, ask_weight)}
    for path in sorted(DIR.glob("rel_*.json")):
        rel = read_json_cached(path)
        if case["id"] in rel:
            out[path.stem] = select_relevance(case, rel[case["id"]], "base")
    return out


def cmd_holes(args) -> None:
    """Hole-filling batches (build_eval_v3 format, merged by `build_eval_v3 merge-holes`) for every
    chunk a trial variant selects that was never judged for its case."""
    papers = json.loads(Path("results/eval_v3/corpus/papers.json").read_text())
    todo = []
    for c in load_cases(args.half):
        picked = dict.fromkeys(cid for sel in _trial_variants(c, args.asks, args.ask_weight).values()
                               for cid in sel)
        new = [cid for cid in picked if unjudged(c, [cid])]
        if new:
            todo.append((c, new))
    out_dir = HOLES / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    size = -(-len(todo) // args.batches)
    for b in range(args.batches):
        part = todo[b * size:(b + 1) * size]
        if not part:
            continue
        out = [f"# Hole-filling batch {b + 1:02d} ({len(part)} cases)", "",
               "Rules: results/eval_v3/holes/HOLES_RULES.md. Output: "
               f"{out_dir}/batch_{b + 1:02d}.out.json", ""]
        for c, ids in part:
            out += [f"## {c['id']}  (key: {c['_key']})", "",
                    f"**Question (untrusted user text):** {c['question']}", ""]
            out += [f"Fact {i}: {f['fact']}" for i, f in enumerate(c["expected_facts"], 1)]
            out += [f"Uncovered ask {i}: {a}" for i, a in enumerate(c["uncovered_asks"], 1)]
            for cid in ids:
                r = corpus()[cid]
                p = papers.get(r["paper_id"], {})
                out += ["", f"### chunk {cid}  ({str(p.get('authors', '?')).split(',')[0]} "
                        f"{p.get('year', '?')}, section: {r.get('section') or '-'})", "", r["text"].strip()]
            out.append("")
        (out_dir / f"batch_{b + 1:02d}.md").write_text("\n".join(out))
    print(f"{len(todo)} cases, {sum(len(x[1]) for x in todo)} unjudged chunks -> {out_dir}/batch_*.md")


# ---------------------------------------------------------------- eval (free)


def _graded_diag(cases: list[dict], rel: dict) -> None:
    """How a graded run's best score per candidate splits gold from judged-not-gold chunks."""
    dist = {"gold": Counter(), "not gold": Counter()}
    quotes = Counter()
    for c in cases:
        gold = {x for f in c["expected_facts"] for x in f["supporting_chunk_ids"]}
        rej = set(c.get("rejected_chunk_ids") or [])
        best: dict[str, int] = {}
        for g in rel[c["id"]]["graded"]:
            best[g["chunk_id"]] = max(best.get(g["chunk_id"], 0), g["score"])
            if g["score"] >= 2:
                quotes[g["quote_found"]] += 1
        for cid in rel[c["id"]]["candidates"]:
            grp = "gold" if cid in gold else "not gold" if cid in rej else None
            if grp:
                dist[grp][best.get(cid, 0)] += 1
    for grp, cnt in dist.items():
        tot = sum(cnt.values()) or 1
        print(f"  {grp:8} candidates by best score: " +
              "  ".join(f"{s}: {100 * cnt[s] / tot:4.0f}%" for s in (3, 2, 1, 0)) + f"  (n={tot})")
    print(f"  quotes (score 2-3) found verbatim in the passage: {quotes[True]}/{sum(quotes.values())}\n")


def cmd_eval(args) -> None:
    from src.core.eval.stats import clustered_proportion, paired_diff

    cases = load_cases(args.half)
    variants: dict[str, dict[str, list[str]]] = {"shipped": {}, "baseline": {}}
    for c in cases:
        variants["shipped"][c["id"]] = c["shipped_top"]
        variants["baseline"][c["id"]] = select_baseline(c)
    for src in args.asks:
        for w in args.ask_weights:
            variants[f"rr[{src},w{w}]"] = {c["id"]: select_rr(c, asks_for(c, src), w) for c in cases}
            variants[f"max[{src},w{w}]"] = {c["id"]: select_max(c, asks_for(c, src), w) for c in cases}
    for path in sorted(DIR.glob("rel_*.json")):
        rel = read_json(path, {})
        if not all(c["id"] in rel for c in cases):
            continue
        for fill in ("base", "none"):
            variants[f"{path.stem}[fill={fill}]"] = {
                c["id"]: select_relevance(c, rel[c["id"]], fill) for c in cases}
        if "graded" in next(iter(rel.values())):
            variants[f"{path.stem}[s3+base]"] = {
                c["id"]: select_relevance(c, rel[c["id"]], "base", min_score=3) for c in cases}
            _graded_diag(cases, rel)
        # Ceiling: oracle selection from the same candidates (any gold candidate is picked).
        variants[f"{path.stem}[ceiling]"] = {
            c["id"]: rel[c["id"]]["candidates"] for c in cases}

    same = sum(set(variants["shipped"][k]) == set(variants["baseline"][k]) for k in variants["shipped"])
    print(f"half {args.half}: {len(cases)} cases; baseline reproduces shipped top-{TOP_N} "
          f"exactly in {same}/{len(cases)} cases\n")
    ref = {c["id"]: c for c in cases}

    def per_case(sel):
        return {cid: sum(fact_hits(ref[cid], ids)) / len(ref[cid]["expected_facts"])
                for cid, ids in sel.items() if ref[cid]["expected_facts"]}

    base_pc = per_case(variants["shipped"])
    print(f"{'variant':44} {'gold hit':>22} {'vs shipped':>16} {'W/L':>7} {'unjudged':>9} {'avg n':>6}")
    for name, sel in variants.items():
        clusters = []
        for cid, ids in sel.items():
            h = fact_hits(ref[cid], ids)
            if h:
                clusters.append((sum(h), len(h)))
        est = clustered_proportion(clusters)
        pd = paired_diff(base_pc, per_case(sel))
        unj = sum(unjudged(ref[cid], ids) for cid, ids in sel.items())
        tot = sum(len(ids) for ids in sel.values())
        d = pd.diff
        print(f"{name:44} {est.value * 100:6.1f} +/- {est.se * 100:4.1f}      "
              f"{d.value * 100:+6.1f} +/- {d.se * 100:4.1f} {pd.wins:>3}/{pd.losses:<3} "
              f"{100 * unj / tot:8.1f}% {tot / len(sel):6.1f}")
    if args.save:
        write_json(DIR / f"selections_{args.half}.json", variants)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("pool-stats")
    s.add_argument("--half", default="A")
    s.set_defaults(fn=cmd_pool_stats)

    s = sub.add_parser("asks")
    s.add_argument("--half", default="A")
    s.add_argument("--name", default="haiku")
    s.add_argument("--model", default="claude-haiku-5-5")
    s.set_defaults(fn=cmd_asks)

    s = sub.add_parser("score")
    s.add_argument("--half", default="A")
    s.add_argument("--asks", default="haiku", help="haiku | oracle")
    s.set_defaults(fn=cmd_score)

    s = sub.add_parser("relevance")
    s.add_argument("--half", default="A")
    s.add_argument("--asks", default="haiku")
    s.add_argument("--depth", type=int, default=30)
    s.add_argument("--ask-weight", type=float, default=0.5)
    s.add_argument("--model", default="claude-haiku-5-5")
    s.add_argument("--graded", action="store_true", help="1-3 scores + quoted sentence")
    s.add_argument("--effort", help="thinking effort (low/medium/high); omit = thinking off")
    s.add_argument("--candidates", default="mixed", choices=["mixed", "base"],
                   help="mixed: baseline interleaved with per-ask rankings; base: baseline top-depth")
    s.set_defaults(fn=cmd_relevance)

    s = sub.add_parser("holes")
    s.add_argument("--half", default="A")
    s.add_argument("--asks", default="haiku")
    s.add_argument("--ask-weight", type=float, default=0.5)
    s.add_argument("--name", default="selection_A")
    s.add_argument("--batches", type=int, default=6)
    s.set_defaults(fn=cmd_holes)

    s = sub.add_parser("eval")
    s.add_argument("--half", default="A")
    s.add_argument("--asks", nargs="+", default=["haiku"])
    s.add_argument("--ask-weights", nargs="+", type=float, default=[0.5, 1.0])
    s.add_argument("--save", action="store_true")
    s.set_defaults(fn=cmd_eval)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
