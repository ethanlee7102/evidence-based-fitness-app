"""Offline tests for the retrieval query rewrite (src/core/query_rewriter.py and the
rewrite path of retrieve_reranked). No network: the LLM, vector fetch and reranker are
stubbed. Runs in the CI `-m "not eval"` gate.
"""

import asyncio

import pytest

import src.core.query_rewriter as qr
import src.core.reranker as rr
import src.core.retrieval as rv
from src.core.reranker import blend_scores, rrf_fuse
from src.schema.rag import ChunkResponse, RetrievalResult
from src.utils.config import config


@pytest.fixture(autouse=True)
def _closed_breaker():
    qr.reset_breaker()
    yield
    qr.reset_breaker()


def _chunk(chunk_id: str, paper_id: str | None = None) -> ChunkResponse:
    return ChunkResponse(
        chunk_id=chunk_id,
        paper_id=paper_id or f"P-{chunk_id}",
        chunk_text=chunk_id,  # the stub reranker keys scores by text
        chunk_index=0,
        similarity=0.5,
        title="Title",
        authors="Author A",
        year=2020,
        category="hypertrophy",
    )


def _run(coro):
    return asyncio.run(coro)


# --- rrf_fuse --------------------------------------------------------------------


def test_rrf_fuse_dedupes_and_rewards_agreement():
    a = [_chunk("x"), _chunk("y"), _chunk("z")]
    b = [_chunk("y"), _chunk("w")]
    fused = rrf_fuse(a, b, limit=10)
    ids = [c.chunk_id for c in fused]
    assert ids[0] == "y"  # in both lists
    assert sorted(ids) == ["w", "x", "y", "z"]  # each chunk once


def test_rrf_fuse_respects_limit_and_tie_order():
    a = [_chunk("a0"), _chunk("a1")]
    b = [_chunk("b0"), _chunk("b1")]
    # a0/b0 tie (rank 0 in one list each); first-seen order breaks the tie.
    assert [c.chunk_id for c in rrf_fuse(a, b, limit=3)] == ["a0", "b0", "a1"]


# --- blend_scores ----------------------------------------------------------------


def test_blend_normalizes_each_query_before_weighting():
    # Rewrite scores run higher overall; normalization must remove that offset.
    q = [0.30, 0.40, 0.50]
    r = [0.80, 0.70, 0.60]
    out = blend_scores(q, r, weight=0.7)
    assert out == pytest.approx([0.3, 0.5, 0.7])  # 0.7*[0,.5,1] + 0.3*[1,.5,0]


def test_blend_weight_one_is_question_order():
    q, r = [0.1, 0.9, 0.5], [0.9, 0.1, 0.5]
    out = blend_scores(q, r, weight=1.0)
    assert sorted(range(3), key=out.__getitem__) == sorted(range(3), key=q.__getitem__)


def test_blend_constant_scores_contribute_nothing():
    out = blend_scores([0.5, 0.5], [0.2, 0.8], weight=0.7)
    assert out == pytest.approx([0.0, 0.3])


def test_blend_rejects_misaligned_lists():
    with pytest.raises(ValueError):
        blend_scores([0.1], [0.1, 0.2], weight=0.7)
    assert blend_scores([], [], weight=0.7) == []


# --- retrieve_reranked with the rewrite --------------------------------------------


class _QueryAwareReranker:
    """Scores depend on (query, passage), like a real cross-encoder."""

    def __init__(self, table: dict[str, dict[str, float]]):
        self.table = table
        self.calls: list[str] = []
        self.fail_for: set[str] = set()

    async def ascore(self, query: str, passages: list[str]) -> list[float]:
        self.calls.append(query)
        if query in self.fail_for:
            raise RuntimeError("Voyage rerank API error 503")
        return [self.table[query][p] for p in passages]


def _setup(monkeypatch, rewrite_text: str | None, rw_fetch_raises: bool = False,
           rewrite_delay_s: float = 0.0):
    q_pool = [_chunk("q0"), _chunk("q1"), _chunk("both")]
    rw_pool = [_chunk("both"), _chunk("r0")]
    fetched: list[str] = []

    async def fake_retrieve_chunks(**kwargs):
        fetched.append(kwargs["query"])
        if kwargs["query"] == "QUESTION":
            return RetrievalResult(chunks=q_pool, query="QUESTION", retrieval_time_ms=10.0,
                                   embedding_time_ms=2.0)
        if rw_fetch_raises:
            raise RuntimeError("db down")
        return RetrievalResult(chunks=rw_pool, query=kwargs["query"], retrieval_time_ms=10.0,
                               embedding_time_ms=3.0)

    rewrite_calls: list[str] = []

    async def fake_rewrite(question):
        rewrite_calls.append(question)
        await asyncio.sleep(rewrite_delay_s)
        return qr.Rewrite(text=rewrite_text, time_ms=900.0) if rewrite_text else None

    # The question favors q0; the rewrite strongly favors r0 (a rewrite-only chunk).
    stub = _QueryAwareReranker({
        "QUESTION": {"q0": 0.60, "q1": 0.40, "both": 0.50, "r0": 0.30},
        "REWRITE": {"q0": 0.50, "q1": 0.45, "both": 0.70, "r0": 0.90},
    })
    monkeypatch.setattr(rv, "retrieve_chunks", fake_retrieve_chunks)
    monkeypatch.setattr(qr, "rewrite_for_retrieval", fake_rewrite)
    monkeypatch.setattr(rr, "_get_reranker", lambda: stub)
    monkeypatch.setattr(config, "RERANK_PROVIDER", "voyage")
    monkeypatch.setattr(config, "QUERY_REWRITE_WEIGHT", 0.7)
    return fetched, rewrite_calls, stub


def _retrieve(**kw):
    # cap 0 = no per-paper cap, so the assertions see the pure blend order.
    return _run(rv.retrieve_reranked("QUESTION", top_n=4, fetch_depth=150, ef_search=500,
                                     per_paper_cap=0, **kw))


def test_rewrite_path_fuses_pools_and_ranks_by_blend(monkeypatch):
    fetched, rewrite_calls, stub = _setup(monkeypatch, "REWRITE")
    out = _retrieve(query_rewrite=True)

    assert rewrite_calls == ["QUESTION"]
    assert sorted(fetched) == ["QUESTION", "REWRITE"]
    assert sorted(stub.calls) == ["QUESTION", "REWRITE"]  # one scoring pass per string
    # Blend (q normalized over pool [.6,.4,.5,.3], rw over [.5,.45,.7,.9], w=0.7):
    #   q0 .7*1+.3*(.05/.45)=.733  both .7*(2/3)+.3*(.25/.45)=.633
    #   r0 .7*0+.3*1=.3            q1 .7*(1/3)+.3*0=.233
    assert [c.chunk_id for c in out.chunks] == ["q0", "both", "r0", "q1"]
    top = out.chunks[0]
    assert top.score_question == 0.60 and top.score_rewrite == 0.50
    assert top.rerank_score == pytest.approx(0.7 + 0.3 * 0.05 / 0.45)
    assert out.retrieval_rewrite == "REWRITE"
    assert out.rewrite_time_ms >= 0.0
    assert out.embedding_time_ms == 5.0  # both fetches embedded


def test_rewrite_failure_is_exactly_the_question_only_path(monkeypatch):
    fetched, rewrite_calls, stub = _setup(monkeypatch, None)
    out = _retrieve(query_rewrite=True)

    assert rewrite_calls == ["QUESTION"]
    assert fetched == ["QUESTION"]  # no rewrite fetch
    assert stub.calls == ["QUESTION"]  # single rerank
    assert [c.chunk_id for c in out.chunks] == ["q0", "both", "q1"]
    assert out.chunks[0].rerank_score == 0.60
    assert out.chunks[0].score_question is None and out.chunks[0].score_rewrite is None
    assert out.retrieval_rewrite is None


def test_failed_rewrite_wait_is_recorded_in_timings(monkeypatch):
    # A slow rewrite that then fails: the request waited for it, so both the rewrite time
    # and stage-1 wall time must show that wait (not just the 10 ms vector fetch).
    _setup(monkeypatch, None, rewrite_delay_s=0.05)
    out = _retrieve(query_rewrite=True)
    assert out.retrieval_rewrite is None
    assert out.rewrite_time_ms >= 45
    assert out.retrieval_time_ms >= 45


def test_rewrite_scoring_failure_falls_back_to_question_scores(monkeypatch):
    _, _, stub = _setup(monkeypatch, "REWRITE")
    stub.fail_for = {"REWRITE"}
    out = _retrieve(query_rewrite=True)
    # Fused pool ranked by the question's scores alone: q0 .6, both .5, q1 .4, r0 .3.
    assert [c.chunk_id for c in out.chunks] == ["q0", "both", "q1", "r0"]
    assert out.chunks[0].rerank_score == 0.60 and out.chunks[0].score_rewrite is None


def test_question_scoring_failure_still_raises(monkeypatch):
    _, _, stub = _setup(monkeypatch, "REWRITE")
    stub.fail_for = {"QUESTION"}
    with pytest.raises(RuntimeError):
        _retrieve(query_rewrite=True)


def test_rewrite_disabled_never_calls_the_rewriter(monkeypatch):
    fetched, rewrite_calls, _ = _setup(monkeypatch, "REWRITE")
    out = _retrieve(query_rewrite=False)
    assert rewrite_calls == []
    assert fetched == ["QUESTION"]
    assert out.retrieval_rewrite is None


def test_config_flag_is_the_default(monkeypatch):
    _, rewrite_calls, _ = _setup(monkeypatch, "REWRITE")
    monkeypatch.setattr(config, "QUERY_REWRITE_ENABLED", True)
    out = _retrieve()
    assert rewrite_calls == ["QUESTION"] and out.retrieval_rewrite == "REWRITE"


def test_rewrite_fetch_failure_still_blends_on_question_pool(monkeypatch):
    _, _, stub = _setup(monkeypatch, "REWRITE", rw_fetch_raises=True)
    out = _retrieve(query_rewrite=True)
    assert sorted(stub.calls) == ["QUESTION", "REWRITE"]
    assert {c.chunk_id for c in out.chunks} == {"q0", "q1", "both"}
    assert out.retrieval_rewrite == "REWRITE"


# --- rewrite_for_retrieval ----------------------------------------------------------


def test_rewriter_skips_without_api_key(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")

    async def boom(**kwargs):
        raise AssertionError("must not call the API without a key")

    monkeypatch.setattr(qr.anthropic_provider, "generate_structured", boom)
    assert _run(qr.rewrite_for_retrieval("do i still get gains")) is None


def test_rewriter_returns_stripped_query_and_sends_validated_prompt(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    seen = {}

    async def fake(**kwargs):
        seen.update(kwargs)
        return {"query": "  exercise technique quality effects on hypertrophy  "}

    monkeypatch.setattr(qr.anthropic_provider, "generate_structured", fake)
    out = _run(qr.rewrite_for_retrieval("do i still get gains with bad form"))
    assert out.text == "exercise technique quality effects on hypertrophy"
    assert seen["system"] == qr.REWRITE_SYSTEM
    assert seen["prompt"] == "do i still get gains with bad form"
    assert seen["model"] == config.QUERY_REWRITE_MODEL


@pytest.mark.parametrize("behaviour", ["api_error", "bad_json", "empty", "timeout"])
def test_rewriter_failures_return_none(monkeypatch, behaviour):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(config, "QUERY_REWRITE_TIMEOUT_S", 0.05)

    async def fake(**kwargs):
        if behaviour == "api_error":
            raise RuntimeError("Anthropic API error 529: overloaded")
        if behaviour == "bad_json":
            return {"not_query": "x"}
        if behaviour == "empty":
            return {"query": "   "}
        await asyncio.sleep(1)  # timeout
        return {"query": "late"}

    monkeypatch.setattr(qr.anthropic_provider, "generate_structured", fake)
    assert _run(qr.rewrite_for_retrieval("q")) is None


def test_breaker_skips_rewrite_after_repeated_failures_then_recovers(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    calls = {"n": 0, "fail": True}

    async def fake(**kwargs):
        calls["n"] += 1
        if calls["fail"]:
            raise RuntimeError("Anthropic API error 529: overloaded")
        return {"query": "recovered query"}

    monkeypatch.setattr(qr.anthropic_provider, "generate_structured", fake)
    for _ in range(qr._BREAKER_THRESHOLD):
        assert _run(qr.rewrite_for_retrieval("q")) is None
    assert calls["n"] == qr._BREAKER_THRESHOLD

    # Open: no API call at all while cooling down.
    assert _run(qr.rewrite_for_retrieval("q")) is None
    assert calls["n"] == qr._BREAKER_THRESHOLD

    # After the cool-down, the next request tries again; a success closes the breaker.
    monkeypatch.setattr(qr, "_skip_until", 0.0)
    calls["fail"] = False
    assert _run(qr.rewrite_for_retrieval("q")).text == "recovered query"
    assert qr._consecutive_failures == 0


def test_follow_up_rewrite_failure_searches_with_the_question(monkeypatch):
    """rag_pipeline._rewrite_query (Gemini fast model): a failure, e.g. the Google budget
    running out, must not fail every follow-up; search with the question as asked."""
    import src.core.rag_pipeline as rp
    from src.core.provider_errors import http_error

    async def broke(**kw):
        raise http_error("google", "Gemini API error", 400, "Billing account is disabled")

    monkeypatch.setattr(rp, "generate", broke)
    history = [{"role": "user", "content": "how much protein?"},
               {"role": "assistant", "content": "About 1.6 g/kg."}]
    assert asyncio.run(rp._rewrite_query("and for older adults?", history)) == "and for older adults?"
