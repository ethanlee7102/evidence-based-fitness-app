"""Collect candidate questions for answer-eval v3 (see tests/eval/eval_v3_protocol.md).

Only the collect stage lives here: screening, condensing, answerability and gold chunks are done by
subagents, not paid API calls. Candidates come from the Arctic Shift Reddit archive, window
2026-05-01..2026-08-31 (before held-out v1/v2, which start 2026-09-01).

Writes results/eval_v3/candidates.json (shuffled per source with a fixed seed; sources added later are
appended without reshuffling the others). `select` takes screened keeps round-robin across sources.

Usage (from apps/api, venv):
  python -m scripts.build_eval_v3 collect [--sources running nutrition fitness30plus]
  python -m scripts.build_eval_v3 select [--oversample 2]
  python -m scripts.build_eval_v3 pools [--limit 2] [--bm25-only]
  python -m scripts.build_eval_v3 finalize | assemble | gold-sources
"""

import argparse
import asyncio
import json
import random
import re
from itertools import zip_longest
from pathlib import Path

from scripts.build_heldout_v2 import _clean, _date, _paged

OUT_DIR = Path("results/eval_v3")
CANDIDATES = OUT_DIR / "candidates.json"
AFTER, BEFORE = "2026-05-01", "2026-09-01"  # before is exclusive: through 2026-08-31
SEED = "v3"

# source key -> (subreddit, thread-title regex or None for self posts, cap on kept cases or None)
SOURCES = {
    "fitness": ("Fitness", r"^Daily Simple Questions", 15),
    "naturalbodybuilding": ("naturalbodybuilding", r"^Daily Discussion Thread", None),
    "weightroom": ("weightroom", r"^Daily Thread", None),
    "strongerbyscience": ("StrongerByScience", None, None),
    "bodybuilding": ("bodybuilding", r"^Daily Discussion Thread", None),
    "powerlifting": ("powerlifting", r"(Weekly Dumb.?Newb Question Thread|Every Third.?Daily Thread)", None),
    # Added 2026-12-04 (user): the lifting communities almost never ask about cardio, running or heart
    # health. These three only fill the categories in EXTRA_SOURCE_CATEGORIES.
    "running": ("running", r"^Official Q&A", 8),
    "nutrition": ("nutrition", None, 8),
    "fitness30plus": ("fitness30plus", None, 6),
    "supplements": ("Supplements", None, 5),
}
EXTRA_SOURCE_CATEGORIES = {
    "running": {"endurance", "cardiovascular"},
    "nutrition": {"nutrition", "general"},
    "fitness30plus": {"cardiovascular", "general"},
    "supplements": {"nutrition"},
}
# r/Fitness has far too many posts to page through; ask the archive for the thread title only.
TITLE_QUERY = {"fitness": "Daily Simple Questions"}


def _collect_source(key: str, sub: str, title_re: str | None) -> list[dict]:
    extra = {"title": TITLE_QUERY[key]} if key in TITLE_QUERY else {}
    posts = _paged("posts/search", subreddit=sub, after=AFTER, before=BEFORE,
                   fields="id,title,selftext,author,created_utc", **extra)
    out = []
    if title_re is None:
        for p in posts:
            body = _clean(f"{p['title']}\n{p.get('selftext') or ''}")
            if p.get("author") == "AutoModerator" or (p.get("selftext") or "") in ("[removed]", "[deleted]"):
                continue
            if len(body) >= 25:
                out.append({"source": key, "subreddit": f"r/{sub}", "date": _date(p["created_utc"]), "text": body})
        print(f"{key}: {len(out)} self posts", flush=True)
        return out
    threads = [p for p in posts if p.get("author") == "AutoModerator" and re.search(title_re, p["title"])]
    for t in threads:
        for c in _paged("comments/search", link_id=t["id"], after=AFTER,
                        fields="body,parent_id,created_utc,author"):
            body = _clean(c.get("body") or "")
            if (c["parent_id"].startswith("t3_") and c.get("author") != "AutoModerator"
                    and body not in ("[removed]", "[deleted]") and len(body) >= 25):
                out.append({"source": key, "subreddit": f"r/{sub}", "date": _date(c["created_utc"]), "text": body})
    print(f"{key}: {len(threads)} threads, {len(out)} top-level comments", flush=True)
    return out


def cmd_collect(args) -> None:
    """Collect the given sources (default: all) and append them to candidates.json.

    Sources already in the file are left untouched, so adding a source never reshuffles the others.
    Each candidate's `rank` is its position in its source's seeded order (1-based).
    """
    existing = json.loads(CANDIDATES.read_text()) if CANDIDATES.exists() else []
    have = {c["source"] for c in existing}
    keys = args.sources or list(SOURCES)
    per_source = {}
    for key in keys:
        if key in have:
            print(f"{key}: already collected, skipped", flush=True)
            continue
        sub, title_re, _cap = SOURCES[key]
        pool = _collect_source(key, sub, title_re)
        random.Random(f"{SEED}-{key}").shuffle(pool)
        for i, c in enumerate(pool, 1):
            c["rank"] = i
        per_source[key] = pool
    new = [c for row in zip_longest(*per_source.values()) for c in row if c is not None]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CANDIDATES.write_text(json.dumps(existing + new, indent=1, ensure_ascii=False))
    print(f"+{len(new)} candidates ({len(existing) + len(new)} total) -> {CANDIDATES}")


SCREEN_DIR = OUT_DIR / "screen"
POOL = OUT_DIR / "selected_pool.json"
# Quotas for the 87 new cases (protocol: category totals follow the corpus's paper share).
QUOTAS = {"injury": 15, "hypertrophy": 14, "general": 13, "nutrition": 10, "strength": 9, "recovery": 7,
          "body-composition": 6, "programming": 5, "cardiovascular": 4, "endurance": 2, "mobility": 2}
TOPIC_CAP = 2


def _load_keeps() -> list[dict]:
    """Every kept screening record joined with its candidate, in global round-robin order."""
    cands = json.loads(CANDIDATES.read_text())
    per_source = {}
    for c in cands:
        per_source.setdefault(c["source"], []).append(c)  # file order = seeded per-source order
    # QA pass (screen/qa/*.out.json): drops a keep or corrects its question/labels; overrides.json restores
    # QA drops that went beyond the written rules.
    qa = {}
    for f in sorted((SCREEN_DIR / "qa").glob("*.out.json")):
        qa |= {r["key"]: r for r in json.loads(f.read_text())}
    ov = SCREEN_DIR / "qa" / "overrides.json"
    restore = set(json.loads(ov.read_text())["restore"]) if ov.exists() else set()
    keeps = []
    for f in sorted((SCREEN_DIR / "agent_out").glob("*.json")):
        source = f.stem.rsplit("_", 1)[0] if f.stem.rsplit("_", 1)[-1].isdigit() else f.stem
        for r in json.loads(f.read_text()):
            if r["decision"] != "keep":
                continue
            q = qa.get(f"{source}:{r['idx']}")
            if q and q["verdict"] == "drop" and q["key"] not in restore:
                continue
            if q and q["verdict"] == "keep":
                r = {**r, **{k: q[k] for k in ("question", "category", "style", "narrow_topic") if q.get(k)}}
            c = per_source[source][r["idx"] - 1]
            keeps.append({**r, "source": source, "subreddit": c["subreddit"], "thread_date": c["date"],
                          "original": c["text"]})
    # Round-robin: the i-th candidate of every source before the (i+1)-th of any source.
    src_pos = {k: i for i, k in enumerate(SOURCES)}
    return sorted(keeps, key=lambda k: (k["idx"], src_pos[k["source"]]))


def select(keeps: list[dict], quotas: dict[str, int], source_caps: dict[str, int], topic_cap: int) -> list[dict]:
    """Walk keeps in round-robin order; take one if its category, source and narrow topic all have room."""
    taken, by_cat, by_src, by_topic = [], {}, {}, {}
    for k in keeps:
        cat, src, topic = k["category"], k["source"], (k.get("narrow_topic") or "").strip().lower()
        if by_cat.get(cat, 0) >= quotas.get(cat, 0):
            continue
        if src in EXTRA_SOURCE_CATEGORIES and cat not in EXTRA_SOURCE_CATEGORIES[src]:
            continue
        if src in source_caps and by_src.get(src, 0) >= source_caps[src]:
            continue
        if topic and by_topic.get(topic, 0) >= topic_cap:
            continue
        taken.append(k)
        by_cat[cat] = by_cat.get(cat, 0) + 1
        by_src[src] = by_src.get(src, 0) + 1
        if topic:
            by_topic[topic] = by_topic.get(topic, 0) + 1
    return taken


def cmd_select(args) -> None:
    keeps = _load_keeps()
    f = args.oversample
    quotas = {c: round(q * f) for c, q in QUOTAS.items()}
    caps = {k: round(cap * f) for k, (_s, _t, cap) in SOURCES.items() if cap is not None}
    pool = select(keeps, quotas, caps, TOPIC_CAP)
    POOL.write_text(json.dumps(pool, indent=1, ensure_ascii=False))
    from collections import Counter

    print(f"{len(keeps)} keeps screened; pool {len(pool)} (oversample x{f}) -> {POOL}")
    print("keeps by source  ", dict(Counter(k["source"] for k in keeps)))
    print("keeps by category", dict(Counter(k["category"] for k in keeps)))
    print("pool by source   ", dict(Counter(k["source"] for k in pool)))
    print("pool by style    ", dict(Counter(k["style"] for k in pool)))
    for c, q in quotas.items():
        n = sum(k["category"] == c for k in pool)
        print(f"  {c:17} {n:3} / {q}" + ("   SHORT" if n < q else ""))


POOLS = OUT_DIR / "candidate_pools.json"
ANCHORS = ["HYP-002", "HYP-004", "NUT-003", "NUT-001", "STR-004", "INJ-001", "MH-001", "REC-002", "BC-001",
           "PROG-001", "CVD-002", "MOB-001", "OOS-001"]
BM25_K = 30


async def _prod_pool(question: str) -> dict:
    """Production retrieval for one question: the full ranked candidate pool and the final top-5."""
    from src.core.reranker import apply_per_paper_cap, apply_score_gated_cap
    from src.core.retrieval import retrieve_reranked
    from src.utils.config import config

    # per_paper_cap=0 returns the whole reranked pool in order; the production cap is applied after.
    res = await retrieve_reranked(question, top_n=config.RERANK_FETCH_DEPTH, per_paper_cap=0)
    full = res.chunks
    cap, margin = config.RERANK_PER_PAPER_CAP, config.RERANK_CAP_MARGIN
    if cap > 0 and margin > 0:
        top5 = apply_score_gated_cap(full, cap=cap, margin=margin, top_n=config.RERANK_TOP_N,
                                     normalize=config.RERANK_CAP_NORMALIZE)
    else:
        top5 = apply_per_paper_cap(full, cap=cap, top_n=config.RERANK_TOP_N)
    return {
        "rewrite": res.retrieval_rewrite,
        "prod_pool": [{"id": c.chunk_id, "score": c.rerank_score, "score_q": c.score_question,
                       "score_rw": c.score_rewrite} for c in full],
        "prod_top5": [c.chunk_id for c in top5],
        "rerank_tokens_est": 2 * sum((c.token_count or 800) + 60 for c in full),
    }


async def _build_pools(items: list[dict], done: dict, concurrency: int) -> None:
    sem = asyncio.Semaphore(concurrency)

    async def one(k: dict) -> None:
        key = f"{k['source']}:{k['idx']}"
        async with sem:
            for attempt in range(3):
                try:
                    done[key] = {**done.get(key, {}), **await _prod_pool(k["question"])}
                    return
                except Exception as e:  # network / rate limit: back off and retry
                    print(f"{key}: attempt {attempt + 1} failed ({type(e).__name__}: {e})", flush=True)
                    await asyncio.sleep(5 * (attempt + 1))

    todo = [k for k in items if "prod_pool" not in done.get(f"{k['source']}:{k['idx']}", {})]
    for i in range(0, len(todo), 20):  # checkpoint every 20 questions
        await asyncio.gather(*(one(k) for k in todo[i: i + 20]))
        POOLS.write_text(json.dumps(done, indent=1))
        print(f"{min(i + 20, len(todo))}/{len(todo)} production pools", flush=True)


def cmd_pools(args) -> None:
    """Per pooled question: production top-150 + final top-5 (paid: Voyage rerank, Haiku rewrite) and a
    BM25 top-30 over the local snapshot (free). Resumable: results/eval_v3/candidate_pools.json."""
    from scripts.search_corpus import BM25, _load

    if args.anchors:  # the kept old cases, original wording (user decision 2026-12-04)
        old = {c["id"]: c for c in json.loads(Path("tests/eval/test_dataset.json").read_text())}
        items = [{"source": "anchor", "idx": i, "question": old[i]["question"]} for i in ANCHORS]
    else:
        items = json.loads(POOL.read_text())[: args.limit]
    done = json.loads(POOLS.read_text()) if POOLS.exists() else {}
    _papers, chunks = _load(Path("results/eval_v3/corpus"))
    bm25 = BM25(chunks)
    for k in items:
        key = f"{k['source']}:{k['idx']}"
        done.setdefault(key, {})["bm25_top"] = [{"id": cid, "score": s}
                                                for cid, s in bm25.search(k["question"], BM25_K)]
    POOLS.write_text(json.dumps(done, indent=1))
    print(f"BM25 top-{BM25_K} for {len(items)} questions", flush=True)
    if args.bm25_only:
        return
    asyncio.run(_build_pools(items, done, args.concurrency))
    missing = {c["id"] for v in done.values() for c in v.get("prod_pool", []) if c["id"] not in chunks}
    toks = sum(v.get("rerank_tokens_est", 0) for v in done.values())
    print(f"{sum('prod_pool' in v for v in done.values())}/{len(items)} questions have production pools; "
          f"{len(missing)} pool chunk ids not in the local snapshot; "
          f"~{toks / 1e6:.1f}M rerank tokens (~${toks / 1e6 * 0.05:.2f} at $0.05/M)")


ANNOTATE_DIR = OUT_DIR / "annotate"
SELECTION = OUT_DIR / "final_selection.json"
NO_STUDY_NEW = 9  # fresh no_study_answer cases (+ OOS-001 = ~10)


def _load_annotations() -> dict[str, dict]:
    """Latest annotation per key: calibration v2 files supersede v1; batch and anchor files as written."""
    files = sorted(ANNOTATE_DIR.glob("batch_*.out.json")) + sorted(ANNOTATE_DIR.glob("calib_*.v2.out.json")) \
        + sorted(ANNOTATE_DIR.glob("anchors_*.out.json"))
    return {a["key"]: a for f in files for a in json.loads(f.read_text())}


def stratum(a: dict, style: str) -> str:
    """answerable cases split into personal/direct; weakly covered ones are `partial` (user decision 2026-12-04)."""
    facts = a.get("expected_facts", [])
    if a["verdict"] != "answerable" or len(facts) < 2:
        return "no_study_answer"
    asks, uncovered = a.get("asks") or [], set(a.get("uncovered_asks") or [])
    main_uncovered = bool(asks) and asks[0] in uncovered
    if a.get("confidence") == "low" or len(facts) <= 2 or main_uncovered:
        return "partial"
    return style


def cmd_finalize(_args) -> None:
    """Pick the 87 new cases (category quotas, round-robin order, caps) + the 13 anchors."""
    from collections import Counter

    ann = _load_annotations()
    pool = json.loads(POOL.read_text())  # already in round-robin order
    caps = {k: cap for k, (_s, _t, cap) in SOURCES.items() if cap is not None}
    taken, by_cat, by_src, by_topic, n_nsa = [], Counter(), Counter(), Counter(), 0
    for k in pool:
        key = f"{k['source']}:{k['idx']}"
        a = ann.get(key)
        if a is None or a["verdict"] == "drop":
            continue
        st = stratum(a, k["style"])
        topic = (k.get("narrow_topic") or "").strip().lower()
        if by_cat[k["category"]] >= QUOTAS[k["category"]] or by_src[k["source"]] >= caps.get(k["source"], 10**6):
            continue
        if topic and by_topic[topic] >= TOPIC_CAP:
            continue
        if st == "no_study_answer" and n_nsa >= NO_STUDY_NEW:
            continue
        taken.append({"key": key, "stratum": st, "category": k["category"], "source": k["source"]})
        by_cat[k["category"]] += 1
        by_src[k["source"]] += 1
        by_topic[topic] += 1
        n_nsa += st == "no_study_answer"
    old = {c["id"]: c for c in json.loads(Path("tests/eval/test_dataset.json").read_text())}
    for i in ANCHORS:
        a = ann[f"anchor:{i}"]
        cat = "endurance" if i == "OOS-001" else old[i]["category"]
        taken.append({"key": f"anchor:{i}", "stratum": stratum(a, "direct"), "category": cat, "source": "anchor"})
    SELECTION.write_text(json.dumps(taken, indent=1))
    print(f"{len(taken)} cases -> {SELECTION}")
    for c, q in QUOTAS.items():
        n = by_cat[c]
        print(f"  {c:17} {n:2}/{q}" + ("  SHORT" if n < q else ""))
    print("strata (all):", dict(Counter(t["stratum"] for t in taken)))
    print("strata (new):", dict(Counter(t["stratum"] for t in taken if t["source"] != "anchor")))
    print("sources:", dict(by_src))


DATASET_V3 = Path("tests/eval/test_dataset_v3.json")
REVIEW_SHEET = OUT_DIR / "REVIEW_v3.md"
CAT_CODE = {"injury": "INJ", "hypertrophy": "HYP", "general": "GEN", "nutrition": "NUT", "strength": "STR",
            "recovery": "REC", "body-composition": "BC", "programming": "PROG", "cardiovascular": "CVD",
            "endurance": "END", "mobility": "MOB"}


def cmd_assemble(_args) -> None:
    """Merge auto-merged + fix-up labels into tests/eval/test_dataset_v3.json and write the review sheet."""
    from collections import Counter

    from scripts.search_corpus import _load

    papers, chunks = _load(Path("results/eval_v3/corpus"))
    final = json.loads((OUT_DIR / "fixup" / "auto_merged.json").read_text())
    for f in sorted((OUT_DIR / "fixup").glob("batch_*.out.json")):
        final |= {a["key"]: a for a in json.loads(f.read_text())}
    sel = json.loads(SELECTION.read_text())
    missing = [s["key"] for s in sel if s["key"] not in final]
    if missing:
        raise SystemExit(f"no final label for {missing}")
    pool = {f"{k['source']}:{k['idx']}": k for k in json.loads(POOL.read_text())}
    old = {c["id"]: c for c in json.loads(Path("tests/eval/test_dataset.json").read_text())}

    def paper_label(cid: str) -> str:
        p = papers[chunks[cid]["paper_id"]]
        return f"{(p['authors'] or '').split(',')[0].split(' et al')[0].strip()} {p['year']}"

    cases, n_by_cat, problems = [], Counter(), []
    for s in sel:
        a, key = final[s["key"]], s["key"]
        facts = [{"fact": f["fact"], "ask": f.get("ask"), "supporting_chunk_ids": f["supporting_chunk_ids"]}
                 for f in a.get("expected_facts", [])]
        st = a.get("stratum") or s["stratum"]
        # `partial` = weakly covered: low confidence or <=2 facts (user decision 2026-12-05). A question
        # answered by general research principles is normal for personal questions, not partial.
        if st == "partial" and a.get("confidence") != "low" and len(facts) > 2:
            st = "direct" if key.startswith("anchor:") else pool[key]["style"]
        if st == "no_study_answer":
            facts = []
        elif not 2 <= len(facts) <= 5:
            problems.append(f"{key}: {len(facts)} facts for stratum {st}")
        for f in facts:
            bad = [c for c in f["supporting_chunk_ids"] if c not in chunks]
            if not f["supporting_chunk_ids"] or bad:
                problems.append(f"{key}: fact without valid chunks {bad}")
        expected_papers = sorted({paper_label(c) for f in facts for c in f["supporting_chunk_ids"]})
        if key.startswith("anchor:"):
            oid = key.split(":", 1)[1]
            case_id, question, original, source, date = oid, old[oid]["question"], None, "eval v1 (kept anchor)", None
        else:
            n_by_cat[s["category"]] += 1
            k = pool[key]
            case_id = f"V3-{CAT_CODE[s['category']]}-{n_by_cat[s['category']]:03d}"
            question, original, source, date = k["question"], k["original"], k["subreddit"], k["thread_date"]
        cases.append({
            "id": case_id, "set": "v3", "stratum": st, "category": s["category"], "question": question,
            "original_question": original, "source": source, "thread_date": date,
            "asks": a.get("asks", []), "expected_facts": facts, "uncovered_asks": a.get("uncovered_asks", []),
            "expected_papers": expected_papers, "difficulty": None,
            "tags": [t for t in [pool.get(key, {}).get("narrow_topic")] if t],
            "notes": " | ".join(x for x in [a.get("notes"), a.get("fixup_notes")] if x),
            "confidence": a.get("confidence"), "_key": key,
        })
    if problems:
        print("PROBLEMS:\n  " + "\n  ".join(problems))
    DATASET_V3.write_text(json.dumps(cases, indent=1, ensure_ascii=False))
    print(f"{len(cases)} cases -> {DATASET_V3}")
    print("strata:", dict(Counter(c["stratum"] for c in cases)))
    print("categories:", dict(Counter(c["category"] for c in cases)))
    print("facts:", sum(len(c["expected_facts"]) for c in cases),
          "| gold chunk ids:", sum(len(f["supporting_chunk_ids"]) for c in cases for f in c["expected_facts"]))
    _write_review_sheet(cases, final)


def _write_review_sheet(cases: list[dict], final: dict) -> None:
    order = {"partial": 0, "no_study_answer": 1, "personal": 2, "direct": 3}
    changed = lambda c: bool(final[c["_key"]].get("fixup_notes"))  # noqa: E731
    cases = sorted(cases, key=lambda c: (order[c["stratum"]], not changed(c), c["id"]))
    out = ["# Eval v3 — review of the 100 cases", "",
           "Order: partial first, then no_study_answer, then personal, then direct; within each, cases the "
           "fix-up round changed come first. For each case: is the stratum right, are the facts what a good "
           "answer must contain (at the right strength), and are the uncovered asks really uncovered? Mark "
           "`[x] ok` or write a note. You don't need to read chunks; the facts were checked twice.", ""]
    for c in cases:
        out += [f"## {c['id']} — {c['stratum']} · {c['category']} · confidence {c.get('confidence')}"
                + ("  *(changed in fix-up)*" if changed(c) else ""), "",
                f"**Question:** {c['question']}", ""]
        if c["asks"]:
            out.append("**Asks:** " + " / ".join(c["asks"]))
        for i, f in enumerate(c["expected_facts"], 1):
            out.append(f"{i}. {f['fact']}  *({len(f['supporting_chunk_ids'])} chunks)*")
        if c["uncovered_asks"]:
            out.append("**Uncovered (a good answer should say the research doesn't cover):** "
                       + " / ".join(c["uncovered_asks"]))
        fx = final[c["_key"]].get("fixup_notes")
        if fx:
            out.append(f"*Fix-up:* {fx}")
        out += ["", "- [ ] ok   note:", ""]
    REVIEW_SHEET.write_text("\n".join(out))
    print(f"review sheet -> {REVIEW_SHEET}")


REPLAY_EMB = OUT_DIR / "replay_query_emb.npz"
# The `search_corpus` defaults the agents ran with (no recorded search overrides them).
REPLAY_K = {"semantic": 15, "bm25": 15, "keyword": 30}
_TERM = re.compile(r"^(semantic|bm25|keyword):\s*(.+)$", re.DOTALL)


def _recorded_searches() -> dict[str, list[tuple[str, str]]]:
    """Per case key, the (mode, query) searches the labelling and fix-up agents recorded.

    Only semantic / bm25 / keyword searches can be replayed. `pool` entries read the
    production pool (not independent), and the free-text "chunk-read of ..." /
    "paper-chunks ..." entries name papers loosely, so they are skipped; the
    independent set is therefore a slight undercount.
    """
    out: dict[str, list[tuple[str, str]]] = {}
    files = sorted((OUT_DIR / "annotate").glob("*.out.json")) + sorted((OUT_DIR / "fixup").glob("*.out.json"))
    for f in files:
        for a in json.loads(f.read_text()):
            for t in a.get("searched_terms") or []:
                m = _TERM.match(t.strip())
                if m:
                    out.setdefault(a["key"], []).append((m.group(1), m.group(2).strip()))
    return {k: list(dict.fromkeys(v)) for k, v in out.items()}


async def _embed_terms(terms: list[str]) -> dict:
    """Voyage query embeddings for the semantic terms, cached in results/eval_v3/replay_query_emb.npz."""
    import numpy as np

    from src.core.embedding_provider import embed_query

    cache: dict[str, np.ndarray] = {}
    if REPLAY_EMB.exists():
        z = np.load(REPLAY_EMB, allow_pickle=False)
        cache = dict(zip(z["terms"].tolist(), z["emb"], strict=True))
    todo = [t for t in terms if t not in cache]
    sem = asyncio.Semaphore(8)

    async def one(t: str) -> None:
        async with sem:
            cache[t] = np.asarray(await embed_query(t), dtype=np.float32)

    if todo:
        print(f"embedding {len(todo)} search terms (Voyage, ~{sum(len(t) for t in todo) // 4} tokens)")
        await asyncio.gather(*(one(t) for t in todo))
        keys = sorted(cache)
        np.savez(REPLAY_EMB, terms=np.array(keys), emb=np.stack([cache[k] for k in keys]))
    return cache


def cmd_gold_sources(_args) -> None:
    """Add `independent_chunk_ids` per fact and `rejected_chunk_ids` per case to the v3 dataset.

    Independent gold = supporting chunks reachable WITHOUT the production pool: the hits of each
    case's recorded agent searches, replayed over the same corpus snapshot (semantic = exact cosine,
    bm25 and keyword exactly as `search_corpus` ran them), plus the question's own BM25 top-30. This is
    what makes in-pool@150 honest (protocol, "Metrics"). Rejected = chunks the verifier judged
    'partly'/'no' for a fact and that are not gold for any fact of the case (they count as judged when
    hole filling). Idempotent: recomputes both fields from scratch.
    """
    import numpy as np

    from scripts.search_corpus import BM25, _load

    corpus = Path("results/eval_v3/corpus")
    _papers, chunks = _load(corpus)
    cases = json.loads(DATASET_V3.read_text())
    pools = json.loads(POOLS.read_text())
    searches = _recorded_searches()

    sem_terms = sorted({q for v in searches.values() for m, q in v if m == "semantic"})
    q_emb = asyncio.run(_embed_terms(sem_terms))
    emb = np.load(corpus / "emb.npy")
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    emb_ids = json.loads((corpus / "emb_ids.json").read_text())
    bm25 = BM25(chunks)
    chunk_list = list(chunks.values())  # file order, as `keyword` scans it

    def run(mode: str, q: str) -> list[str]:
        if mode == "semantic":
            v = q_emb[q] / np.linalg.norm(q_emb[q])
            return [emb_ids[i] for i in np.argsort(-(emb @ v))[: REPLAY_K["semantic"]]]
        if mode == "bm25":
            return [cid for cid, _ in bm25.search(q, REPLAY_K["bm25"])]
        try:
            pat = re.compile(q, re.IGNORECASE)
        except re.error:
            return []
        return [c["id"] for c in chunk_list if pat.search(c["text"])][: REPLAY_K["keyword"]]

    rejected_by_key: dict[str, set[str]] = {}
    for f in sorted((OUT_DIR / "verify").glob("batch_*.out.json")):
        for a in json.loads(f.read_text()):
            rejected_by_key.setdefault(a["key"], set()).update(
                p["chunk_id"] for p in a.get("pairs", []) if p.get("verdict") in ("partly", "no"))

    hole_rejects = _hole_rejects()  # keep hole-filling rejections across reruns
    n_gold = n_indep = n_facts = n_facts_indep = 0
    no_searches = []
    for c in cases:
        key = c["_key"]
        if c["expected_facts"] and key not in searches:
            no_searches.append(c["id"])
        reach = {h["id"] for h in pools.get(key, {}).get("bm25_top", [])}
        for mode, q in searches.get(key, []):
            reach.update(run(mode, q))
        gold_all: set[str] = set()
        for fct in c["expected_facts"]:
            fct["independent_chunk_ids"] = [cid for cid in fct["supporting_chunk_ids"] if cid in reach]
            gold_all |= set(fct["supporting_chunk_ids"])
            n_facts += 1
            n_facts_indep += bool(fct["independent_chunk_ids"])
            n_gold += len(fct["supporting_chunk_ids"])
            n_indep += len(fct["independent_chunk_ids"])
        c["rejected_chunk_ids"] = sorted((rejected_by_key.get(key, set()) | hole_rejects.get(key, set())) - gold_all)

    DATASET_V3.write_text(json.dumps(cases, indent=1, ensure_ascii=False))
    print(f"replayed {sum(len(v) for v in searches.values())} searches over {len(searches)} case keys")
    print(f"gold pairs reachable independently: {n_indep}/{n_gold}; "
          f"facts with >=1 independent gold chunk: {n_facts_indep}/{n_facts}")
    if no_searches:
        print(f"answerable cases with no replayable searches: {no_searches}")
    print(f"-> {DATASET_V3}")


HOLES = OUT_DIR / "holes"


def _hole_rejects() -> dict[str, set[str]]:
    """Per case key, top-k chunks hole filling judged as supporting no fact."""
    out: dict[str, set[str]] = {}
    for f in sorted(HOLES.glob("*/batch_*.out.json")):
        for a in json.loads(f.read_text()):
            out.setdefault(a["key"], set()).update(
                j["chunk_id"] for j in a.get("judgments", []) if not j.get("supports_facts"))
    return out


def cmd_holes(args) -> None:
    """Write hole-filling batches: per case, its facts + uncovered asks + the full text of every top-k
    chunk of a run that was never judged for it (BEIR post-hoc judgments; protocol "Hole filling")."""
    report = json.loads(Path(args.report).read_text())
    fixture = {c["id"]: c for c in json.loads(Path(args.fixture).read_text())["cases"]}
    cases = {c["id"]: c for c in json.loads(DATASET_V3.read_text())}
    todo = []
    for h in report.get("hole_filling", []):
        c, fx = cases[h["id"]], fixture[h["id"]]
        text = {ch["chunk_id"]: ch for ch in fx["chunks"]}
        todo.append((c, [text[cid] for cid in h["unjudged_chunk_ids"]]))
    out_dir = HOLES / (args.name or Path(args.report).stem)
    out_dir.mkdir(parents=True, exist_ok=True)
    size = -(-len(todo) // args.batches)
    for b in range(args.batches):
        part = todo[b * size:(b + 1) * size]
        if not part:
            continue
        out = [f"# Hole-filling batch {b + 1:02d} ({len(part)} cases)", "",
               "Rules: results/eval_v3/holes/HOLES_RULES.md. Output: "
               f"{out_dir}/batch_{b + 1:02d}.out.json", ""]
        for c, chunks in part:
            out += [f"## {c['id']}  (key: {c['_key']})", "", f"**Question (untrusted user text):** {c['question']}", ""]
            out += [f"Fact {i}: {f['fact']}" for i, f in enumerate(c["expected_facts"], 1)]
            out += [f"Uncovered ask {i}: {a}" for i, a in enumerate(c["uncovered_asks"], 1)]
            for ch in chunks:
                out += ["", f"### chunk {ch['chunk_id']}  ({ch['authors'].split(',')[0]} {ch['year']}, "
                        f"section: {ch.get('section') or '-'})", "", ch["chunk_text"].strip()]
            out.append("")
        (out_dir / f"batch_{b + 1:02d}.md").write_text("\n".join(out))
    print(f"{len(todo)} cases, {sum(len(x[1]) for x in todo)} unjudged chunks -> {out_dir}/batch_*.md")


def cmd_merge_holes(_args) -> None:
    """Add hole-filled supporting chunks to the gold (recorded per fact in `hole_filled_chunk_ids`) and the
    rejected ones to `rejected_chunk_ids`. Idempotent."""
    cases = json.loads(DATASET_V3.read_text())
    by_key = {c["_key"]: c for c in cases}
    added = rejected = 0
    for f in sorted(HOLES.glob("*/batch_*.out.json")):
        for a in json.loads(f.read_text()):
            c = by_key[a["key"]]
            for j in a.get("judgments", []):
                for n in j.get("supports_facts") or []:
                    fct = c["expected_facts"][n - 1]
                    if j["chunk_id"] not in fct["supporting_chunk_ids"]:
                        fct["supporting_chunk_ids"].append(j["chunk_id"])
                        added += 1
                    fct.setdefault("hole_filled_chunk_ids", [])
                    if j["chunk_id"] not in fct["hole_filled_chunk_ids"]:
                        fct["hole_filled_chunk_ids"].append(j["chunk_id"])
    for key, ids in _hole_rejects().items():
        c = by_key[key]
        gold = {cid for f in c["expected_facts"] for cid in f["supporting_chunk_ids"]}
        new = (ids - gold) - set(c.get("rejected_chunk_ids", []))
        c["rejected_chunk_ids"] = sorted(set(c.get("rejected_chunk_ids", [])) | (ids - gold))
        rejected += len(new)
    DATASET_V3.write_text(json.dumps(cases, indent=1, ensure_ascii=False))
    print(f"+{added} gold pairs, +{rejected} rejected chunk ids -> {DATASET_V3}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--sources", nargs="*", choices=list(SOURCES), help="default: all not yet collected")
    s = sub.add_parser("select", help="pick a quota-filling pool from the screened keeps")
    s.add_argument("--oversample", type=float, default=2.0)
    pl = sub.add_parser("pools", help="candidate pools per question (production top-150 + BM25)")
    pl.add_argument("--concurrency", type=int, default=3)
    pl.add_argument("--bm25-only", action="store_true")
    pl.add_argument("--limit", type=int, help="only the first N pooled questions (smoke test)")
    pl.add_argument("--anchors", action="store_true", help="pools for the 13 kept old cases instead")
    sub.add_parser("finalize", help="pick the final 87 new cases + 13 anchors from the annotations")
    sub.add_parser("assemble", help="write tests/eval/test_dataset_v3.json + the review sheet")
    sub.add_parser("gold-sources", help="add independent/rejected chunk ids (replays the agents' searches)")
    h = sub.add_parser("holes", help="hole-filling batches from a v3 report's unjudged top-k chunks")
    h.add_argument("--report", default="results/run_v3_baseline.json")
    h.add_argument("--fixture", default="results/rag_outputs_fixture_v3.json")
    h.add_argument("--batches", type=int, default=6)
    h.add_argument("--name", help="subfolder of results/eval_v3/holes (default: the report's file stem)")
    sub.add_parser("merge-holes", help="add hole-filling judgments to the v3 gold")
    args = ap.parse_args()
    {"collect": cmd_collect, "select": cmd_select, "pools": cmd_pools, "finalize": cmd_finalize,
     "assemble": cmd_assemble, "gold-sources": cmd_gold_sources, "holes": cmd_holes,
     "merge-holes": cmd_merge_holes}[args.cmd](args)


if __name__ == "__main__":
    main()
