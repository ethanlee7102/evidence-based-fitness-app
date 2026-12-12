"""LLM relevance check: choose the generator's passages by what they actually state.

The reranker scores each chunk against the question, so passages that merely share the
topic crowd out the ones that answer it: on eval v3, a gold chunk is in the reranked top
30 for ~75% of facts but in the final 10 for only ~58%. Here a fast LLM reads the top
candidates and grades, per ask of the question, which passages state an answer:

  3 = states a result/recommendation that directly answers the ask (matching population)
  2 = states a relevant result, but for part of the ask or a different population
  1 = on topic, states no answer (background, methods, a bare citation)

Selection takes score-3 passages first, then score-2, round-robin across asks (so every
ask gets its best passages), under the per-paper cap, and fills any remaining slots from
the reranker's order. Validated offline in scripts/selection_trial.py (eval v3,
gold hit@10 vs the reranker alone: +6.5 +/-2.2 on tuning half A, +12.4 +/-3.2 on held-out
half B; thinking off beat thinking on). Changing either prompt changes the experiment:
re-run the trial before shipping an edit.

The asks come from a second small call that runs concurrently with the retrieval rewrite,
so it adds no latency. The grading call runs after reranking (~3.5s median, ~26k input
tokens). Failure is never fatal: any error or timeout returns None and the caller keeps
the reranker's own selection.
"""

import asyncio
import logging
import time
from collections import Counter
from dataclasses import dataclass

from src.core import anthropic_provider
from src.schema.rag import ChunkResponse
from src.utils.config import config

logger = logging.getLogger(__name__)

# --- asks ------------------------------------------------------------------------

# The exact prompt used in scripts/selection_trial.py (`asks`).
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

MAX_ASKS = 4

# --- grading ---------------------------------------------------------------------

# The exact prompt used in scripts/selection_trial.py (`relevance --graded`).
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

_ASKS_MAX_TOKENS = 400
_GRADE_MAX_TOKENS = 4000
MIN_SCORE = 2  # scores below this never jump the reranker's order

# Circuit breaker (as in query_rewriter): during an outage, skip the check for a cool-down
# instead of making every request wait for the timeout.
_BREAKER_THRESHOLD = 3
_BREAKER_COOLDOWN_S = 60.0
_consecutive_failures = 0
_skip_until = 0.0


def _record_failure() -> None:
    global _consecutive_failures, _skip_until
    _consecutive_failures += 1
    if _consecutive_failures >= _BREAKER_THRESHOLD:
        _skip_until = time.monotonic() + _BREAKER_COOLDOWN_S
        logger.warning(f"Relevance check failed {_consecutive_failures}x in a row; skipping it "
                       f"for {_BREAKER_COOLDOWN_S:.0f}s")


def _record_success() -> None:
    global _consecutive_failures, _skip_until
    _consecutive_failures = 0
    _skip_until = 0.0


def reset_breaker() -> None:
    """Close the breaker (tests)."""
    _record_success()


def _available() -> bool:
    if not config.ANTHROPIC_API_KEY:
        logger.warning("Relevance check skipped: ANTHROPIC_API_KEY not configured")
        return False
    if time.monotonic() < _skip_until:
        logger.info("Relevance check skipped: circuit breaker open after repeated failures")
        return False
    return True


@dataclass
class Grade:
    chunk_id: str
    ask: int      # 0-based index into the asks
    score: int    # 1-3
    quote: str


async def split_asks(question: str) -> list[str] | None:
    """The question's separate asks (1-4 research-style queries), or None on any failure."""
    if not _available():
        return None
    start = time.perf_counter()
    try:
        out = await asyncio.wait_for(
            anthropic_provider.generate_structured(
                prompt=question, schema=ASKS_SCHEMA, system=ASKS_SYSTEM,
                max_tokens=_ASKS_MAX_TOKENS, model=config.RELEVANCE_CHECK_MODEL,
            ),
            timeout=config.RELEVANCE_ASKS_TIMEOUT_S,
        )
        asks = [str(a).strip() for a in out["asks"] if str(a).strip()][:MAX_ASKS]
    except Exception as e:  # timeout, HTTP/API error, malformed output
        elapsed = (time.perf_counter() - start) * 1000
        logger.warning(f"Ask split failed after {elapsed:.0f}ms ({type(e).__name__}: {e})")
        _record_failure()
        return None
    _record_success()
    return asks or None


def build_grading_prompt(question: str, asks: list[str], chunks: list[ChunkResponse]) -> str:
    """Question, numbered asks, numbered passages (1-based), as in the offline trial."""
    lines = [f"Question: {question}", "", "Asks:"]
    lines += [f"{i + 1}. {a}" for i, a in enumerate(asks)]
    lines += ["", "Passages:"]
    for i, c in enumerate(chunks):
        lines.append(f"[{i + 1}] (section: {c.section or 'n/a'})\n{c.chunk_text}\n")
    return "\n".join(lines)


def parse_grades(out: dict, asks: list[str], chunks: list[ChunkResponse]) -> list[Grade]:
    """Map the model's 1-based passage/ask numbers to chunks; drop out-of-range entries."""
    grades = []
    for g in out.get("grades") or []:
        p, k, s = g.get("passage", 0) - 1, g.get("ask", 0) - 1, g.get("score")
        if 0 <= p < len(chunks) and 0 <= k < len(asks) and s in (1, 2, 3):
            grades.append(Grade(chunks[p].chunk_id, k, s, str(g.get("quote") or "")))
    return grades


async def grade_candidates(
    question: str, asks: list[str], chunks: list[ChunkResponse]
) -> list[Grade] | None:
    """Grade `chunks` against each ask (thinking off), or None on any failure."""
    if not chunks or not _available():
        return None
    start = time.perf_counter()
    try:
        out = await asyncio.wait_for(
            anthropic_provider.generate_structured(
                prompt=build_grading_prompt(question, asks, chunks),
                schema=GRADED_SCHEMA, system=GRADED_SYSTEM,
                max_tokens=_GRADE_MAX_TOKENS, model=config.RELEVANCE_CHECK_MODEL,
            ),
            timeout=config.RELEVANCE_CHECK_TIMEOUT_S,
        )
        grades = parse_grades(out, asks, chunks)
    except Exception as e:  # timeout, HTTP/API error, malformed output
        elapsed = (time.perf_counter() - start) * 1000
        logger.warning(f"Relevance check failed after {elapsed:.0f}ms ({type(e).__name__}: {e}); "
                       f"keeping the reranker's selection")
        _record_failure()
        return None
    _record_success()
    elapsed = (time.perf_counter() - start) * 1000
    logger.info(f"Relevance check ({elapsed:.0f}ms): {len(chunks)} candidates, {len(asks)} asks, "
                f"{sum(g.score == 3 for g in grades)} x3, {sum(g.score == 2 for g in grades)} x2")
    return grades


def _round_robin(
    lists: list[list[ChunkResponse]],
    picked: list[ChunkResponse],
    top_n: int,
    cap: int,
) -> list[ChunkResponse]:
    """Take the next unused chunk from each list in turn, under a hard per-paper cap
    (cap <= 0: no cap), until `top_n` are picked. Extends a copy of `picked`."""
    out = list(picked)
    seen = {c.chunk_id for c in out}
    per_paper = Counter(c.paper_id for c in out)
    limit = cap if cap > 0 else top_n + 1
    ptr = [0] * len(lists)
    while len(out) < top_n:
        progressed = False
        for i, lst in enumerate(lists):
            while ptr[i] < len(lst):
                c = lst[ptr[i]]
                ptr[i] += 1
                if c.chunk_id in seen or per_paper[c.paper_id] >= limit:
                    continue
                out.append(c)
                seen.add(c.chunk_id)
                per_paper[c.paper_id] += 1
                progressed = True
                break
            if len(out) >= top_n:
                break
        if not progressed:
            break
    return out


def select_by_grades(
    ranked: list[ChunkResponse],
    grades: list[Grade],
    n_asks: int,
    top_n: int,
    cap: int,
    min_score: int = MIN_SCORE,
) -> list[ChunkResponse]:
    """Pick `top_n` chunks: score-3 chunks first, then score-2 (down to `min_score`), each
    round-robin across asks in the reranker's order; then fill from `ranked`. Pure."""
    rank = {c.chunk_id: i for i, c in enumerate(ranked)}
    by_id = {c.chunk_id: c for c in ranked}
    picked: list[ChunkResponse] = []
    for score in range(3, min_score - 1, -1):
        per_ask = []
        for k in range(n_asks):
            ids = {g.chunk_id for g in grades if g.ask == k and g.score == score and g.chunk_id in by_id}
            if ids:
                per_ask.append([by_id[i] for i in sorted(ids, key=rank.__getitem__)])
        if per_ask:
            picked = _round_robin(per_ask, picked, top_n, cap)
    return _round_robin([ranked], picked, top_n, cap)
