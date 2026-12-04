"""Build the held-out real-question set v2 (see tests/eval/heldout_v2_protocol.md).

Stages:
  collect  pull candidate questions from the Arctic Shift Reddit archive -> results/heldout_v2/candidates.json
  screen   per candidate, one LLM call: keep/drop (protocol rules), condense, label; stops per source
           once its quota is met -> results/heldout_v2/screened.json
  finalize near-duplicate check (Voyage embeddings) + write tests/eval/heldout_v2_questions.json

Usage:
  python -m scripts.build_heldout_v2 collect
  python -m scripts.build_heldout_v2 screen
  python -m scripts.build_heldout_v2 finalize
"""

import argparse
import asyncio
import json
import random
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from scripts.eval_query_rewrite import PRICES, _anthropic, _text

OUT_DIR = Path("results/heldout_v2")
CANDIDATES = OUT_DIR / "candidates.json"
SCREENED = OUT_DIR / "screened.json"
FINAL = Path("tests/eval/heldout_v2_questions.json")
API = "https://arctic-shift.photon-reddit.com/api"
AFTER, BEFORE = "2026-09-01", "2026-12-04"
MODEL = "claude-sonnet-5-5"
CONDENSE_OVER = 280

# source key -> (subreddit, thread-title regex or None for self posts, quota)
SOURCES = {
    "naturalbodybuilding": ("naturalbodybuilding", r"^Daily Discussion Thread", 70),
    "weightroom": ("weightroom", r"^Daily Thread", 50),
    "strongerbyscience": ("StrongerByScience", None, 50),
    "bodybuilding": ("bodybuilding", r"^Daily Discussion Thread", 40),
    "powerlifting": ("powerlifting", r"(Weekly Dumb.?Newb Question Thread|Every Third.?Daily Thread)", 40),
}

_http = httpx.Client(timeout=60.0)


def _get(path: str, **params) -> list[dict]:
    for attempt in range(6):
        time.sleep(1.5)
        try:
            r = _http.get(f"{API}/{path}", params=params)
            d = r.json()
        except (httpx.HTTPError, ValueError):
            d = {"error": "http"}
        if d.get("data") is not None:
            return d["data"]
        time.sleep(3 * (attempt + 1))  # "Timeout. Maybe slow down a bit"
    raise RuntimeError(f"Arctic Shift failed: {path} {params}")


def _paged(path: str, **params) -> list[dict]:
    out, after = [], params.pop("after")
    while True:
        page = _get(path, after=after, sort="asc", limit=100, **params)
        out += page
        if len(page) < 100:
            return out
        after = page[-1]["created_utc"] + 1


def _clean(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\[([^\]]*)\]\(\s*\)", r"\1", text)  # markdown links whose URL was removed
    return re.sub(r"\s+", " ", text).strip()


def _date(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d")


def cmd_collect(_args) -> None:
    cands = []
    for key, (sub, title_re, _q) in SOURCES.items():
        posts = _paged("posts/search", subreddit=sub, after=AFTER, before=BEFORE,
                       fields="id,title,selftext,author,created_utc")
        if title_re is None:
            for p in posts:
                body = _clean(f"{p['title']}\n{p.get('selftext') or ''}")
                if p.get("author") == "AutoModerator" or (p.get("selftext") or "") in ("[removed]", "[deleted]"):
                    continue
                if len(body) >= 25:
                    cands.append({"source": key, "subreddit": f"r/{sub}", "date": _date(p["created_utc"]),
                                  "text": body})
            print(f"{key}: {sum(c['source'] == key for c in cands)} self posts", flush=True)
            continue
        threads = [p for p in posts if p.get("author") == "AutoModerator" and re.search(title_re, p["title"])]
        n0 = len(cands)
        for t in threads:
            for c in _paged("comments/search", link_id=t["id"], after=AFTER,
                            fields="body,parent_id,created_utc,author"):
                body = _clean(c.get("body") or "")
                if (c["parent_id"].startswith("t3_") and c.get("author") != "AutoModerator"
                        and body not in ("[removed]", "[deleted]") and len(body) >= 25):
                    cands.append({"source": key, "subreddit": f"r/{sub}", "date": _date(c["created_utc"]),
                                  "text": body})
        print(f"{key}: {len(threads)} threads, {len(cands) - n0} top-level comments", flush=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CANDIDATES.write_text(json.dumps(cands, indent=1))
    print(f"{len(cands)} candidates -> {CANDIDATES}")


SCREEN_SYSTEM = """You prepare an evaluation set of real questions for an evidence-based fitness chatbot whose \
knowledge base is exercise-science and sports-nutrition research papers. You get one Reddit post or comment.

1. KEEP or DROP. Keep it if it asks something an answer grounded in exercise-science or nutrition research \
could address: training, programming, exercise selection, technique principles, hypertrophy, strength, cardio, \
nutrition, legal supplements, body composition, recovery, sleep, pain/injury management, health conditions and \
exercise. Drop (give the code) if it is mainly:
  media_product: a recommendation for media, people, products, brands, apps, coaches or named programs
  poll: a poll of other people's numbers or experiences with no question research could answer
  form_or_program: a form check needing video/photo, or troubleshooting a specific named program/spreadsheet
  logistics: gear, gym etiquette or logistics, competition/federation rules, meet-day logistics
  peds: performance-enhancing drugs (dosing, cycles)
  diagnosis: a personal diagnosis that needs an exam (pain management questions are kept)
  not_question: not a question, a rant, or unanswerable without missing context

2. If kept, write `question`: what this person would type to a chatbot.
  - If the post is 280 characters or shorter and is a clean question, copy it exactly.
  - Otherwise condense it to 1-3 sentences in the poster's own voice: first person, keep their slang, \
abbreviations, casual tone and style. Do NOT translate slang into technical terms and do NOT add terms, facts, \
assumptions or specificity they did not write.
  - Keep details that change the answer: age, sex, training age, injury or condition, goal, the numbers asked about.
  - Keep at most two asks; if there are more, keep the main one.

3. Labels: `style` = personal (the ask depends on the poster's situation) or direct (a general question). \
`topic` = the closest of the allowed values."""

SCREEN_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["keep", "drop"]},
        "drop_code": {"type": "string", "enum": ["none", "media_product", "poll", "form_or_program", "logistics",
                                                 "peds", "diagnosis", "not_question"]},
        "question": {"type": "string"},
        "style": {"type": "string", "enum": ["personal", "direct"]},
        "topic": {"type": "string", "enum": ["training", "hypertrophy", "strength", "technique", "nutrition",
                                             "supplements", "body_composition", "recovery", "cardio",
                                             "injury_pain", "health_population", "other"]},
    },
    "required": ["decision", "drop_code", "question", "style", "topic"],
    "additionalProperties": False,
}


async def _screen_one(c: dict, sem: asyncio.Semaphore) -> dict:
    async with sem:
        data = await _anthropic({
            "model": MODEL, "max_tokens": 4000, "system": SCREEN_SYSTEM,
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCREEN_SCHEMA}},
            "messages": [{"role": "user", "content": f"<post>\n{c['text'][:4000]}\n</post>"}],
        })
    v = json.loads(_text(data))
    return {**c, **v, "usage": {k: data["usage"][k] for k in ("input_tokens", "output_tokens")}}


async def cmd_screen(args) -> None:
    cands = json.loads(CANDIDATES.read_text())
    done = json.loads(SCREENED.read_text()) if SCREENED.exists() else []
    seen = {(d["source"], d["text"]) for d in done}
    sem = asyncio.Semaphore(args.concurrency)
    for key, (_s, _t, quota) in SOURCES.items():
        pool = [c for c in cands if c["source"] == key]
        random.Random(f"v2-{key}").shuffle(pool)
        pool = [c for c in pool if (key, c["text"]) not in seen]
        while sum(d["source"] == key and d["decision"] == "keep" for d in done) < quota and pool:
            need = quota - sum(d["source"] == key and d["decision"] == "keep" for d in done)
            wave, pool = pool[: max(8, int(need * 1.5))], pool[max(8, int(need * 1.5)):]
            done += await asyncio.gather(*(_screen_one(c, sem) for c in wave))
            SCREENED.write_text(json.dumps(done, indent=1))
        kept = [d for d in done if d["source"] == key and d["decision"] == "keep"]
        print(f"{key}: kept {len(kept)} of {sum(d['source'] == key for d in done)} screened", flush=True)
    pi, po = PRICES[MODEL]
    cost = sum(d["usage"]["input_tokens"] * pi + d["usage"]["output_tokens"] * po for d in done) / 1e6
    print(f"screened {len(done)} total; cumulative screening cost ${cost:.2f}")


def cmd_finalize(args) -> None:
    import numpy as np

    done = json.loads(SCREENED.read_text())
    kept = []
    for key, (_s, _t, quota) in SOURCES.items():
        kept += [d for d in done if d["source"] == key and d["decision"] == "keep"][:quota]
    vecs = asyncio.run(_embed([k["question"] for k in kept]))
    m = np.array(vecs)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    sim = m @ m.T
    dups = [(i, j, float(sim[i, j])) for i in range(len(kept)) for j in range(i + 1, len(kept))
            if sim[i, j] >= args.dup_threshold]
    for i, j, s in dups:
        print(f"possible duplicate ({s:.3f}):\n  {kept[i]['question'][:150]}\n  {kept[j]['question'][:150]}")
    out = []
    for n, k in enumerate(kept, 1):
        out.append({
            "id": f"R2-{k['source'][:4].upper()}-{n:03d}", "set": "real-v2", "category": "real",
            "source": k["subreddit"], "thread_date": k["date"], "style": k["style"], "topic": k["topic"],
            "question": k["question"].strip(), "original": k["text"],
            "condensed": k["question"].strip() != k["text"].strip(),
        })
    FINAL.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"{len(out)} questions -> {FINAL}; {len(dups)} possible duplicate pairs (review before use)")


async def _embed(texts: list[str]) -> list[list[float]]:
    from src.core.embedding_provider import embed_query

    sem = asyncio.Semaphore(4)

    async def one(t):
        async with sem:
            return await embed_query(t)
    return await asyncio.gather(*(one(t) for t in texts))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("collect")
    s = sub.add_parser("screen")
    s.add_argument("--concurrency", type=int, default=4)
    f = sub.add_parser("finalize")
    f.add_argument("--dup-threshold", type=float, default=0.92)
    args = ap.parse_args()
    if args.cmd == "collect":
        cmd_collect(args)
    elif args.cmd == "screen":
        asyncio.run(cmd_screen(args))
    else:
        cmd_finalize(args)


if __name__ == "__main__":
    main()
