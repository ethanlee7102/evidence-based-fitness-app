"""Retrieval query rewriter: casual gym question -> research-paper search query.

The reranker scores chunks against the user's wording, and casual phrasing ("am I just
accelerating stalls?") under-ranks chunks that are already in the candidate pool. A fast
LLM restates the question in research terms; retrieval then uses BOTH strings (see
`retrieve_reranked`). The rewrite never replaces the question: reranking against the
rewrite alone lowered nDCG@5 by 0.069 on the held-out set.

Not to be confused with `rag_pipeline._rewrite_query`, which turns a multi-turn follow-up
into a standalone question. That runs first; this rewrites its output for search.

Failure is never fatal: any error or timeout returns None and the caller falls back to
the question-only path.
"""

import asyncio
import logging
import time
from dataclasses import dataclass

from src.core import anthropic_provider
from src.utils.config import config

logger = logging.getLogger(__name__)

# The exact prompt validated in scripts/eval_query_rewrite.py (results/rewrite/v2). Changing
# it changes the experiment: re-run the eval before shipping an edit.
REWRITE_SYSTEM = (
    "You rewrite questions from gym-goers into a search query for a library of "
    "exercise-science and sports-nutrition research papers (meta-analyses, trials, reviews).\n"
    "Rules:\n"
    "- Return ONE search query of 8-25 words in the `query` field.\n"
    "- Keep the user's actual question; do not answer it.\n"
    "- Drop personal details (age, bodyweight, exact weights, days, names of apps or programs) "
    "unless they change the research question (e.g. older adults, women, beginners, an injury).\n"
    "- Translate gym slang into research terms (e.g. 'gains' -> muscle hypertrophy and strength; "
    "'cut' -> energy deficit; 'bulk' -> energy surplus; 'DOMS' -> delayed onset muscle soreness).\n"
    "- If the question is about a personal situation, state the general principle it depends on "
    "(e.g. a stalled bench press with big weight jumps -> load progression and microloading at a strength plateau).\n"
    "- Do not invent facts, numbers or study findings.\n"
    "Examples:\n"
    "Q: do i still get gains with bad form -> exercise technique quality and range of motion effects on muscle hypertrophy\n"
    "Q: been sick a week, will i lose my progress? -> short-term detraining effects on muscle strength and size after one to two weeks off\n"
    "Q: should i take creatine on a cut -> creatine supplementation during energy restriction effects on lean mass and performance"
)

REWRITE_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
    "additionalProperties": False,
}

_MAX_TOKENS = 200

# Circuit breaker: during an Anthropic outage every request would otherwise wait the full
# QUERY_REWRITE_TIMEOUT_S before falling back. After this many consecutive failures, skip
# the rewrite for a cool-down, then try again (one success closes the breaker).
_BREAKER_THRESHOLD = 3
_BREAKER_COOLDOWN_S = 60.0
_consecutive_failures = 0
_skip_until = 0.0  # time.monotonic() deadline


def _record_failure() -> None:
    global _consecutive_failures, _skip_until
    _consecutive_failures += 1
    if _consecutive_failures >= _BREAKER_THRESHOLD:
        _skip_until = time.monotonic() + _BREAKER_COOLDOWN_S
        logger.warning(f"Query rewrite failed {_consecutive_failures}x in a row; skipping it "
                       f"for {_BREAKER_COOLDOWN_S:.0f}s")


def _record_success() -> None:
    global _consecutive_failures, _skip_until
    _consecutive_failures = 0
    _skip_until = 0.0


def reset_breaker() -> None:
    """Close the breaker (tests)."""
    _record_success()


@dataclass
class Rewrite:
    text: str
    time_ms: float


async def rewrite_for_retrieval(question: str) -> Rewrite | None:
    """Rewrite `question` into a research search query, or None on any failure.

    Bounded by config.QUERY_REWRITE_TIMEOUT_S (wall clock, including retries inside
    the HTTP client), so a slow API can delay a request by at most that much.
    """
    if not config.ANTHROPIC_API_KEY:
        logger.warning("Query rewrite skipped: ANTHROPIC_API_KEY not configured")
        return None
    if time.monotonic() < _skip_until:
        logger.info("Query rewrite skipped: circuit breaker open after repeated failures")
        return None
    start = time.perf_counter()
    try:
        out = await asyncio.wait_for(
            anthropic_provider.generate_structured(
                prompt=question,
                schema=REWRITE_SCHEMA,
                system=REWRITE_SYSTEM,
                max_tokens=_MAX_TOKENS,
                model=config.QUERY_REWRITE_MODEL,
            ),
            timeout=config.QUERY_REWRITE_TIMEOUT_S,
        )
        text = str(out["query"]).strip()
    except Exception as e:  # timeout, HTTP/API error, malformed output: fall back
        elapsed = (time.perf_counter() - start) * 1000
        logger.warning(f"Query rewrite failed after {elapsed:.0f}ms ({type(e).__name__}: {e}); "
                       f"using question-only retrieval")
        _record_failure()
        return None
    _record_success()  # the API answered; an empty query below is a model quirk, not an outage
    elapsed = (time.perf_counter() - start) * 1000
    if not text:
        logger.warning("Query rewrite returned an empty query; using question-only retrieval")
        return None
    logger.info(f"Retrieval rewrite ({elapsed:.0f}ms): \"{question[:60]}\" -> \"{text[:80]}\"")
    return Rewrite(text=text, time_ms=elapsed)
