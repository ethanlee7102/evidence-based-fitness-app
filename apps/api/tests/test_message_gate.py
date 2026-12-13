"""Offline tests for the message gate (src/core/message_gate.py), its place in
rag_query_stream (concurrent with retrieval; a skip cancels retrieval), and the compact
writer history. No network: the LLM call and retrieval are stubbed.
"""

import asyncio

import pytest

import src.core.message_gate as mg
import src.core.rag_pipeline as rp
from src.core.message_gate import GateDecision
from src.schema.rag import ChunkResponse, RetrievalResult
from src.utils.config import config


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def gate_on(monkeypatch):
    monkeypatch.setattr(config, "MESSAGE_GATE_ENABLED", True)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")


def _stub_llm(monkeypatch, out=None, exc=None, delay=0.0):
    calls = []

    async def fake(**kw):
        calls.append(kw)
        if delay:
            await asyncio.sleep(delay)
        if exc:
            raise exc
        return out

    monkeypatch.setattr(mg.anthropic_provider, "generate_structured", fake)
    return calls


ANSWER = "**Bottom line:** Do 10 sets a week.\n\n## Details\n\n" + "Long detail. " * 200


# --- gate_message ------------------------------------------------------------------


def test_small_talk_gets_the_reply(gate_on, monkeypatch):
    _stub_llm(monkeypatch, {"route": "small_talk", "reply": " You're welcome! "})
    d = _run(mg.gate_message("thanks!", [{"role": "user", "content": "sets?"},
                                         {"role": "assistant", "content": ANSWER}]))
    assert (d.route, d.reply, d.needs_research) == ("small_talk", "You're welcome!", False)


def test_research_has_no_reply(gate_on, monkeypatch):
    _stub_llm(monkeypatch, {"route": "research", "reply": "ignored"})
    d = _run(mg.gate_message("why?"))
    assert (d.route, d.reply, d.needs_research) == ("research", None, True)


@pytest.mark.parametrize("out,exc", [
    (None, RuntimeError("Anthropic API error 529")),  # API error
    ({"reply": "hi"}, None),  # malformed: no route
    ({"route": "off_topic", "reply": "  "}, None),  # a skip with nothing to send
])
def test_any_failure_means_research(gate_on, monkeypatch, out, exc):
    _stub_llm(monkeypatch, out, exc)
    assert _run(mg.gate_message("hi")).needs_research


def test_timeout_means_research(gate_on, monkeypatch):
    monkeypatch.setattr(config, "MESSAGE_GATE_TIMEOUT_S", 0.01)
    _stub_llm(monkeypatch, {"route": "small_talk", "reply": "hi"}, delay=1.0)
    assert _run(mg.gate_message("hi")).needs_research


@pytest.mark.parametrize("enabled,key", [(False, "test-key"), (True, "")])
def test_disabled_or_no_key_skips_the_call(monkeypatch, enabled, key):
    monkeypatch.setattr(config, "MESSAGE_GATE_ENABLED", enabled)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", key)
    calls = _stub_llm(monkeypatch, {"route": "small_talk", "reply": "hi"})
    assert _run(mg.gate_message("hi")).needs_research
    assert calls == []


def test_prompt_shows_recent_turns_with_answers_shortened():
    history = [{"role": "user", "content": f"q{i}"} if i % 2 == 0
               else {"role": "assistant", "content": ANSWER} for i in range(6)]
    prompt = mg.build_prompt("thanks!", history)
    assert "q0" not in prompt and "q2" in prompt and "q4" in prompt  # last 4 messages
    assert "Assistant: Do 10 sets a week." in prompt  # the bottom line, not the details
    assert "Long detail" not in prompt
    assert prompt.endswith("Latest user message:\nthanks!")
    assert "first in the conversation" in mg.build_prompt("hi", None)


def test_answer_without_bottom_line_is_truncated():
    prompt = mg.build_prompt("ok", [{"role": "assistant", "content": "x" * 5000}])
    assert "x" * 600 + "…" in prompt and "x" * 601 not in prompt


# --- writer_history ----------------------------------------------------------------


def test_writer_history_keeps_questions_and_bottom_lines():
    history = [{"role": "user", "content": "How many sets?"},
               {"role": "assistant", "content": ANSWER},
               {"role": "user", "content": "thanks"},
               {"role": "assistant", "content": "You're welcome!"}]  # no bottom line: kept
    assert rp.writer_history(history) == [
        {"role": "user", "content": "How many sets?"},
        {"role": "assistant", "content": "**Bottom line:** Do 10 sets a week."},
        {"role": "user", "content": "thanks"},
        {"role": "assistant", "content": "You're welcome!"},
    ]
    assert rp.writer_history(None) is None and rp.writer_history([]) == []


# --- rag_query_stream --------------------------------------------------------------


def _chunk() -> ChunkResponse:
    return ChunkResponse(chunk_id="c1", paper_id="p1", chunk_text="t", chunk_index=0,
                         similarity=0.5, title="T", authors="A", year=2020, category="general")


@pytest.fixture
def pipeline(monkeypatch):
    """Stub retrieval (slow enough to be cancelled) and the writer; record what happens."""
    state = {"retrieval_started": False, "retrieval_cancelled": False, "writer_history": None,
             "retrieval_s": 0.5, "retrieval_error": None}

    async def fake_retrieve(query, history, top_k, category):
        state["retrieval_started"] = True
        try:
            await asyncio.sleep(state["retrieval_s"])
        except asyncio.CancelledError:
            state["retrieval_cancelled"] = True
            raise
        if state["retrieval_error"]:
            raise state["retrieval_error"]
        return query, RetrievalResult(chunks=[_chunk()], query=query, retrieval_time_ms=1.0,
                                      embedding_time_ms=1.0)

    class FakeWriter:
        def __init__(self, prompt, system, max_tokens, history=None):
            state["writer_history"] = history
            self.model = "writer"

        async def stream(self):
            yield "answer"

    monkeypatch.setattr(rp, "_retrieve", fake_retrieve)
    monkeypatch.setattr(rp, "WriterStream", FakeWriter)
    return state


async def _collect(result):
    return "".join([t async for t in result.stream])


def test_gated_message_replies_without_research(monkeypatch, pipeline):
    async def gate(message, history):
        await asyncio.sleep(0.01)  # retrieval is under way when the gate decides
        return GateDecision("off_topic", "I only cover exercise science.", 5.0)

    monkeypatch.setattr(rp, "gate_message", gate)

    async def go():
        r = await rp.rag_query_stream("capital of France?")
        return r, await _collect(r)

    r, text = _run(go())
    assert (r.route, text, r.chunks, r.grounded) == (
        "off_topic", "I only cover exercise science.", [], False)
    assert r.model == config.MESSAGE_GATE_MODEL
    assert pipeline["retrieval_started"] and pipeline["retrieval_cancelled"]


def test_research_runs_retrieval_concurrently_with_the_gate(monkeypatch, pipeline):
    async def slow_gate(message, history):
        await asyncio.sleep(0.4)
        return GateDecision("research", None, 400.0)

    monkeypatch.setattr(rp, "gate_message", slow_gate)
    history = [{"role": "user", "content": "q"}, {"role": "assistant", "content": ANSWER}]

    async def go():
        loop = asyncio.get_running_loop()
        start = loop.time()
        r = await rp.rag_query_stream("why?", history=history)
        return r, loop.time() - start, await _collect(r)

    r, elapsed, text = _run(go())
    assert (r.route, text, len(r.chunks)) == ("research", "answer", 1)
    assert elapsed < 0.75  # gate 0.4 s + retrieval 0.5 s overlapped, not 0.9 s in series
    assert not pipeline["retrieval_cancelled"]
    assert pipeline["writer_history"][1]["content"] == "**Bottom line:** Do 10 sets a week."


def test_retrieval_failure_during_a_skip_is_logged_and_the_reply_still_sent(
        monkeypatch, pipeline, caplog):
    pipeline["retrieval_s"] = 0.0
    pipeline["retrieval_error"] = RuntimeError("voyage down")

    async def gate(message, history):
        await asyncio.sleep(0.05)  # retrieval has already failed
        return GateDecision("small_talk", "Hi!", 50.0)

    monkeypatch.setattr(rp, "gate_message", gate)

    async def go():
        r = await rp.rag_query_stream("hi")
        return r, await _collect(r)

    r, text = _run(go())
    assert (r.route, text) == ("small_talk", "Hi!")
    assert "voyage down" in caplog.text


def test_retrieval_failure_on_a_research_question_propagates(monkeypatch, pipeline):
    pipeline["retrieval_s"] = 0.0
    pipeline["retrieval_error"] = RuntimeError("voyage down")

    async def gate(message, history):
        return GateDecision("research", None, 1.0)

    monkeypatch.setattr(rp, "gate_message", gate)
    with pytest.raises(RuntimeError, match="voyage down"):
        _run(rp.rag_query_stream("how many sets?"))


def test_cancelled_request_cancels_retrieval(monkeypatch, pipeline):
    """A client disconnect while the gate waits cancels the request: retrieval stops too."""
    async def slow_gate(message, history):
        await asyncio.sleep(5)

    monkeypatch.setattr(rp, "gate_message", slow_gate)

    async def go():
        task = asyncio.create_task(rp.rag_query_stream("how many sets?"))
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0)
        return task.cancelled(), pipeline["retrieval_cancelled"]  # before asyncio.run's cleanup

    assert _run(go()) == (True, True)
