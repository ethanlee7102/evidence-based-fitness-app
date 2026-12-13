"""Offline tests for the LLM relevance check (src/core/relevance_check.py and its stage in
retrieve_reranked). No network: the LLM, vector fetch and reranker are stubbed. Runs in the
CI `-m "not eval"` gate.
"""

import asyncio

import pytest

import src.core.relevance_check as rc
import src.core.reranker as rr
import src.core.retrieval as rv
from src.core.relevance_check import Grade, build_grading_prompt, parse_grades, select_by_grades
from src.schema.rag import ChunkResponse, RetrievalResult
from src.utils.config import config


@pytest.fixture(autouse=True)
def _closed_breaker():
    rc.reset_breaker()
    yield
    rc.reset_breaker()


def _chunk(chunk_id: str, paper_id: str | None = None, section: str | None = None) -> ChunkResponse:
    return ChunkResponse(
        chunk_id=chunk_id,
        paper_id=paper_id or f"P-{chunk_id}",
        chunk_text=f"text of {chunk_id}",
        section=section,
        chunk_index=0,
        similarity=0.5,
        title="Title",
        authors="Author A",
        year=2020,
        category="hypertrophy",
    )


def _ids(chunks):
    return [c.chunk_id for c in chunks]


def _run(coro):
    return asyncio.run(coro)


# --- select_by_grades (pure) --------------------------------------------------------

RANKED = [_chunk(f"c{i}") for i in range(8)]


def test_no_grades_is_the_reranked_order():
    assert _ids(select_by_grades(RANKED, [], n_asks=1, top_n=4, cap=0)) == ["c0", "c1", "c2", "c3"]


def test_score_3_before_score_2_before_fill():
    grades = [Grade("c5", 0, 2, "q"), Grade("c6", 0, 3, "q"), Grade("c1", 0, 1, "")]
    out = select_by_grades(RANKED, grades, n_asks=1, top_n=4, cap=0)
    # c6 (3), c5 (2), then the reranked order; a score-1 chunk never jumps the queue.
    assert _ids(out) == ["c6", "c5", "c0", "c1"]


def test_round_robin_across_asks_within_a_score():
    # Ask 0 has three score-3 chunks, ask 1 has one: ask 1 must not be crowded out.
    grades = [Grade("c1", 0, 3, "q"), Grade("c2", 0, 3, "q"), Grade("c3", 0, 3, "q"),
              Grade("c7", 1, 3, "q")]
    out = select_by_grades(RANKED, grades, n_asks=2, top_n=3, cap=0)
    assert _ids(out) == ["c1", "c7", "c2"]


def test_within_an_ask_the_reranked_order_breaks_ties():
    grades = [Grade("c4", 0, 3, "q"), Grade("c2", 0, 3, "q")]
    assert _ids(select_by_grades(RANKED, grades, n_asks=1, top_n=2, cap=0)) == ["c2", "c4"]


def test_hard_per_paper_cap_applies_to_graded_and_fill():
    ranked = [_chunk("a1", "A"), _chunk("a2", "A"), _chunk("a3", "A"), _chunk("b1", "B"),
              _chunk("b2", "B")]
    grades = [Grade("a3", 0, 3, "q"), Grade("a2", 0, 3, "q")]
    out = select_by_grades(ranked, grades, n_asks=1, top_n=4, cap=2)
    assert _ids(out) == ["a2", "a3", "b1", "b2"]  # a1 is over paper A's cap of 2


def test_duplicate_grades_and_unknown_ids_are_ignored():
    grades = [Grade("c3", 0, 3, "q"), Grade("c3", 1, 3, "q"), Grade("zz", 0, 3, "q")]
    out = select_by_grades(RANKED, grades, n_asks=2, top_n=3, cap=0)
    assert _ids(out) == ["c3", "c0", "c1"]


def test_short_pool_returns_what_there_is():
    out = select_by_grades(RANKED[:2], [Grade("c1", 0, 3, "q")], n_asks=1, top_n=5, cap=0)
    assert _ids(out) == ["c1", "c0"]


# --- prompt + parsing ---------------------------------------------------------------


def test_grading_prompt_numbers_asks_and_passages_from_one():
    p = build_grading_prompt("Q?", ["ask a", "ask b"], [_chunk("x", section="Results"), _chunk("y")])
    assert "Question: Q?" in p
    assert "1. ask a\n2. ask b" in p
    assert "[1] (section: Results)\ntext of x" in p
    assert "[2] (section: n/a)\ntext of y" in p


def test_parse_grades_maps_numbers_and_drops_out_of_range():
    chunks = [_chunk("x"), _chunk("y")]
    out = {"grades": [
        {"passage": 2, "ask": 1, "score": 3, "quote": "s"},
        {"passage": 3, "ask": 1, "score": 3, "quote": "s"},   # no passage 3
        {"passage": 1, "ask": 2, "score": 2, "quote": "s"},   # no ask 2
        {"passage": 1, "ask": 1, "score": 5, "quote": "s"},   # bad score
    ]}
    assert parse_grades(out, ["only ask"], chunks) == [Grade("y", 0, 3, "s")]


# --- LLM calls (stubbed) ------------------------------------------------------------


def _key(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")


def test_split_asks_strips_and_caps(monkeypatch):
    _key(monkeypatch)

    async def fake(**kw):
        assert kw["system"] == rc.ASKS_SYSTEM and kw["model"] == config.RELEVANCE_CHECK_MODEL
        return {"asks": [" a ", "", "b", "c", "d", "e"]}

    monkeypatch.setattr(rc.anthropic_provider, "generate_structured", fake)
    assert _run(rc.split_asks("q")) == ["a", "b", "c", "d"]


@pytest.mark.parametrize("behaviour", ["raise", "timeout", "malformed"])
def test_llm_failures_return_none(monkeypatch, behaviour):
    _key(monkeypatch)
    monkeypatch.setattr(config, "RELEVANCE_CHECK_TIMEOUT_S", 0.05)
    monkeypatch.setattr(config, "RELEVANCE_ASKS_TIMEOUT_S", 0.05)

    async def fake(**kw):
        if behaviour == "raise":
            raise RuntimeError("Anthropic API error 529")
        if behaviour == "timeout":
            await asyncio.sleep(1)
        return {"unexpected": True} if kw["system"] == rc.ASKS_SYSTEM else {"grades": "nope"}

    monkeypatch.setattr(rc.anthropic_provider, "generate_structured", fake)
    assert _run(rc.split_asks("q")) is None
    assert _run(rc.grade_candidates("q", ["a"], [_chunk("x")])) is None


def test_no_api_key_skips_without_calling(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")

    async def boom(**kw):
        raise AssertionError("must not call the API without a key")

    monkeypatch.setattr(rc.anthropic_provider, "generate_structured", boom)
    assert _run(rc.split_asks("q")) is None
    assert _run(rc.grade_candidates("q", ["a"], [_chunk("x")])) is None


def test_breaker_opens_after_repeated_failures(monkeypatch):
    _key(monkeypatch)
    calls = []

    async def fake(**kw):
        calls.append(1)
        raise RuntimeError("down")

    monkeypatch.setattr(rc.anthropic_provider, "generate_structured", fake)
    for _ in range(rc._BREAKER_THRESHOLD):
        assert _run(rc.grade_candidates("q", ["a"], [_chunk("x")])) is None
    n = len(calls)
    assert _run(rc.grade_candidates("q", ["a"], [_chunk("x")])) is None
    assert len(calls) == n  # open breaker: no call


# --- the stage inside retrieve_reranked ---------------------------------------------


class _StubReranker:
    async def ascore(self, query, passages):
        # c0 best ... c5 worst
        return [1.0 - int(p.split("c")[-1]) / 10 for p in passages]


def _setup(monkeypatch, asks, grades):
    pool = [_chunk(f"c{i}") for i in range(6)]

    async def fake_retrieve_chunks(**kw):
        return RetrievalResult(chunks=pool, query=kw["query"], retrieval_time_ms=10.0)

    seen = {}

    async def fake_split(q):
        seen["split"] = q
        return asks

    async def fake_grade(q, a, chunks):
        seen["grade"] = (q, a, _ids(chunks))
        return grades

    monkeypatch.setattr(rv, "retrieve_chunks", fake_retrieve_chunks)
    monkeypatch.setattr(rr, "_get_reranker", lambda: _StubReranker())
    monkeypatch.setattr(config, "RERANK_PROVIDER", "voyage")
    monkeypatch.setattr(rc, "split_asks", fake_split)
    monkeypatch.setattr(rc, "grade_candidates", fake_grade)
    monkeypatch.setattr(config, "RELEVANCE_CHECK_DEPTH", 4)
    return seen


def _retrieve(**kw):
    return _run(rv.retrieve_reranked("QUESTION", top_n=3, fetch_depth=150, ef_search=500,
                                     per_paper_cap=0, **kw))


def test_check_selects_by_grades_from_the_top_candidates(monkeypatch):
    seen = _setup(monkeypatch, ["ask a", "ask b"], [Grade("c3", 1, 3, "q"), Grade("c2", 0, 2, "q")])
    out = _retrieve(relevance_check=True)
    assert seen["split"] == "QUESTION"
    assert seen["grade"] == ("QUESTION", ["ask a", "ask b"], ["c0", "c1", "c2", "c3"])  # depth 4
    assert _ids(out.chunks) == ["c3", "c2", "c0"]
    assert out.relevance_applied and out.retrieval_asks == ["ask a", "ask b"]
    assert out.candidate_ids == ["c0", "c1", "c2", "c3", "c4", "c5"]  # pool order unchanged


def test_failed_check_is_exactly_the_reranker_selection(monkeypatch):
    _setup(monkeypatch, ["ask a"], None)
    out = _retrieve(relevance_check=True)
    off = _retrieve(relevance_check=False)
    assert _ids(out.chunks) == _ids(off.chunks) == ["c0", "c1", "c2"]
    assert not out.relevance_applied
    assert out.relevance_time_ms >= 0.0


def test_failed_ask_split_grades_against_the_question(monkeypatch):
    seen = _setup(monkeypatch, None, [Grade("c2", 0, 3, "q")])
    out = _retrieve(relevance_check=True)
    assert seen["grade"][1] == ["QUESTION"]
    assert _ids(out.chunks)[0] == "c2" and out.relevance_applied
    assert out.retrieval_asks is None


def test_check_off_never_calls_the_llm(monkeypatch):
    seen = _setup(monkeypatch, ["a"], [Grade("c2", 0, 3, "q")])
    monkeypatch.setattr(config, "RELEVANCE_CHECK_ENABLED", False)
    out = _retrieve()
    assert seen == {} and not out.relevance_applied and out.retrieval_asks is None


def test_cancelled_retrieval_cancels_the_ask_split(monkeypatch):
    """The chat's message gate cancels retrieval for small talk: the background ask split
    (a paid call) must stop too, not run on unread."""
    _setup(monkeypatch, ["ask"], None)
    state = {}

    async def slow_split(q):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            state["split_cancelled"] = True
            raise

    async def slow_fetch(**kw):
        await asyncio.sleep(5)

    monkeypatch.setattr(rc, "split_asks", slow_split)
    monkeypatch.setattr(rv, "retrieve_chunks", slow_fetch)

    async def go():
        task = asyncio.create_task(rv.retrieve_reranked("Q", relevance_check=True))
        await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0)  # let the split's cancellation run
        return state.get("split_cancelled")  # read before asyncio.run cancels leftovers

    assert _run(go())
