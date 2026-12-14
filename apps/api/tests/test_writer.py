"""Offline tests for the answer writer (src/core/writer.py) and the Anthropic stream.

Covers: what the Claude stream sends and yields (text only, effort, history, no sampling
params, long read timeout), how it reports refusals / mid-stream errors / truncation, and
the writer's fallback: to the Gemini model when the Claude writer fails before its first
text, never after text has been sent, and the model actually used is recorded.
No network: the HTTP client and provider calls are stubbed.
"""

import asyncio
import json

import pytest

from src.core import anthropic_provider, rag_pipeline, writer
from src.schema.rag import StreamingRAGResult
from src.utils.config import config

# --- Anthropic stream ----------------------------------------------------------------------

class _FakeStream:
    def __init__(self, events, status_code=200):
        self.status_code = status_code
        self._lines = [f"event: {e.get('type')}\ndata: {json.dumps(e)}" for e in events]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aread(self):
        return b'{"type":"error","error":{"type":"overloaded_error"}}'

    async def aiter_lines(self):
        for block in self._lines:
            for line in block.split("\n"):
                yield line


def _text(t):
    return {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": t}}


def _stop(reason):
    return {"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": 9}}


END = {"type": "message_stop"}


THINKING = [
    {"type": "message_start", "message": {"usage": {"input_tokens": 100}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "x"}},
]


def _patch_stream(monkeypatch, events, status_code=200):
    seen = {}

    def fake_stream(method, url, headers=None, json=None, timeout=None):
        seen.update(payload=json, timeout=timeout, headers=headers)
        return _FakeStream(events, status_code)

    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic_provider.client, "stream", fake_stream)
    return seen


def _collect(gen):
    async def run():
        return [t async for t in gen]
    return asyncio.run(run())


def test_stream_yields_only_text_and_sends_effort_and_history(monkeypatch):
    seen = _patch_stream(monkeypatch, THINKING + [_text("Hello "), _text("world."), _stop("end_turn"), END])
    history = [{"role": "assistant", "content": "orphan"},  # leading assistant turn: dropped
               {"role": "user", "content": "first q"}, {"role": "assistant", "content": "first a"}]
    out = _collect(anthropic_provider.generate_stream(
        "prompt", system="sys", max_tokens=500, model="claude-sonnet-5-5", effort="medium",
        messages=history))

    assert out == ["Hello ", "world."]
    p = seen["payload"]
    assert p["stream"] is True and p["model"] == "claude-sonnet-5-5" and p["system"] == "sys"
    assert p["output_config"] == {"effort": "medium"}
    assert "temperature" not in p and "thinking" not in p  # Sonnet 5.5 rejects both forms
    assert [m["role"] for m in p["messages"]] == ["user", "assistant", "user"]
    assert p["messages"][-1]["content"] == "prompt"
    assert seen["timeout"].read >= 120
    assert seen["headers"]["x-api-key"] == "test-key"


def test_stream_refusal_raises(monkeypatch):
    _patch_stream(monkeypatch, THINKING + [_stop("refusal"), END])
    with pytest.raises(anthropic_provider.AnthropicRefusal):
        _collect(anthropic_provider.generate_stream("p", model="claude-sonnet-5-5"))


def test_stream_error_event_raises(monkeypatch):
    _patch_stream(monkeypatch, [_text("Partial"),
                                {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}])
    with pytest.raises(RuntimeError, match="overloaded_error"):
        _collect(anthropic_provider.generate_stream("p", model="claude-sonnet-5-5"))


def test_stream_non_200_raises(monkeypatch):
    _patch_stream(monkeypatch, [], status_code=529)
    with pytest.raises(RuntimeError, match="529"):
        _collect(anthropic_provider.generate_stream("p", model="claude-sonnet-5-5"))


def test_stream_warns_on_max_tokens(monkeypatch, caplog):
    _patch_stream(monkeypatch, [_text("cut"), _stop("max_tokens"), END])
    with caplog.at_level("WARNING"):
        assert _collect(anthropic_provider.generate_stream("p", model="claude-sonnet-5-5")) == ["cut"]
    assert "truncated" in caplog.text


def test_stream_cut_off_without_message_stop_raises(monkeypatch):
    """A connection closed mid-answer must not pass as a complete answer."""
    _patch_stream(monkeypatch, THINKING + [_text("Half an ans")])
    with pytest.raises(RuntimeError, match="message_stop"):
        _collect(anthropic_provider.generate_stream("p", model="claude-sonnet-5-5"))


def test_generate_refusal_raises(monkeypatch):
    class _Resp:
        status_code = 200

        def json(self):
            return {"content": [], "stop_reason": "refusal", "usage": {}}

    async def fake_post(*a, **kw):
        return _Resp()

    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic_provider.client, "post", fake_post)
    with pytest.raises(anthropic_provider.AnthropicRefusal):
        asyncio.run(anthropic_provider.generate("p", model="claude-sonnet-5-5"))


# --- Writer routing and fallback -------------------------------------------------------------

@pytest.fixture
def sonnet_with_fallback(monkeypatch):
    monkeypatch.setattr(config, "LLM_MODEL", "claude-sonnet-5-5")
    monkeypatch.setattr(config, "LLM_EFFORT", "medium")
    monkeypatch.setattr(config, "LLM_FALLBACK_MODEL", "gemini-4-hydrogen")
    monkeypatch.setattr(config, "LLM_THINKING_LEVEL", "medium")


def _fake_streams(monkeypatch, by_model):
    """by_model: model -> list of text pieces, or an Exception (raised before any text),
    or (pieces, Exception) (raised after the pieces)."""
    calls = []

    def fake_stream_with(model, prompt, system, max_tokens, history):
        calls.append(model)
        spec = by_model[model]

        async def gen():
            if isinstance(spec, Exception):
                raise spec
            pieces, err = spec if isinstance(spec, tuple) else (spec, None)
            for p in pieces:
                yield p
            if err:
                raise err
        return gen()

    monkeypatch.setattr(writer, "_stream_with", fake_stream_with)
    return calls


def test_writer_routes_claude_with_effort_and_gemini_with_thinking(monkeypatch, sonnet_with_fallback):
    seen = {}

    async def fake_claude(**kw):
        seen["claude"] = kw
        return "claude answer"

    monkeypatch.setattr(writer.anthropic_provider, "generate", fake_claude)
    assert asyncio.run(writer.write("p", "sys", 1000)) == ("claude answer", "claude-sonnet-5-5")
    assert seen["claude"]["effort"] == "medium" and seen["claude"]["model"] == "claude-sonnet-5-5"
    assert "temperature" not in seen["claude"]

    async def fake_gemini(**kw):
        seen["gemini"] = kw
        return "gemini answer"

    monkeypatch.setattr(config, "LLM_MODEL", "gemini-4-hydrogen")
    monkeypatch.setattr(writer.llm_provider, "generate", fake_gemini)
    assert asyncio.run(writer.write("p", "sys", 1000)) == ("gemini answer", "gemini-4-hydrogen")
    assert seen["gemini"]["thinking_level"] == "medium" and seen["gemini"]["model"] == "gemini-4-hydrogen"


def test_write_falls_back_when_the_writer_fails(monkeypatch, sonnet_with_fallback):
    async def boom(**kw):
        raise RuntimeError("Anthropic API error 529: overloaded")

    async def fake_gemini(**kw):
        return "fallback answer"

    monkeypatch.setattr(writer.anthropic_provider, "generate", boom)
    monkeypatch.setattr(writer.llm_provider, "generate", fake_gemini)
    assert asyncio.run(writer.write("p", "sys", 1000)) == ("fallback answer", "gemini-4-hydrogen")


def test_write_raises_when_fallback_disabled(monkeypatch, sonnet_with_fallback):
    async def boom(**kw):
        raise RuntimeError("down")

    monkeypatch.setattr(config, "LLM_FALLBACK_MODEL", "")
    monkeypatch.setattr(writer.anthropic_provider, "generate", boom)
    with pytest.raises(RuntimeError, match="down"):
        asyncio.run(writer.write("p", "sys", 1000))


def test_stream_falls_back_before_first_text(monkeypatch, sonnet_with_fallback):
    calls = _fake_streams(monkeypatch, {
        "claude-sonnet-5-5": anthropic_provider.AnthropicRefusal("declined"),
        "gemini-4-hydrogen": ["From ", "Gemini."],
    })
    ws = writer.WriterStream(prompt="p", system="s", max_tokens=100)
    assert ws.model == "claude-sonnet-5-5"
    assert _collect(ws.stream()) == ["From ", "Gemini."]
    assert calls == ["claude-sonnet-5-5", "gemini-4-hydrogen"]
    assert ws.model == "gemini-4-hydrogen"


def test_stream_does_not_fall_back_after_text_was_sent(monkeypatch, sonnet_with_fallback):
    calls = _fake_streams(monkeypatch, {
        "claude-sonnet-5-5": (["Half an "], RuntimeError("Anthropic stream error: overloaded")),
        "gemini-4-hydrogen": ["never"],
    })
    ws = writer.WriterStream(prompt="p", system="s", max_tokens=100)
    got = []

    async def run():
        async for t in ws.stream():
            got.append(t)

    with pytest.raises(RuntimeError, match="overloaded"):
        asyncio.run(run())
    assert got == ["Half an "] and calls == ["claude-sonnet-5-5"]


def test_streaming_result_records_the_fallback_model(monkeypatch, sonnet_with_fallback):
    _fake_streams(monkeypatch, {"claude-sonnet-5-5": RuntimeError("down"),
                                "gemini-4-hydrogen": ["ok"]})
    ws = writer.WriterStream(prompt="p", system="s", max_tokens=100)
    result = StreamingRAGResult(
        chunks=[], query="q", rewritten_query=None, prompt_sent="p", retrieval_time_ms=0.0,
        embedding_time_ms=0.0, rerank_time_ms=0.0, model=ws.model, grounded=False, stream=None)
    result.stream = rag_pipeline._relay(ws, result)
    assert result.model == "claude-sonnet-5-5"
    assert _collect(result.stream) == ["ok"]
    assert result.model == "gemini-4-hydrogen"


def test_stream_falls_back_when_the_writer_produces_no_text(monkeypatch, sonnet_with_fallback):
    """e.g. thinking used the whole max_tokens budget: no text, so nothing was sent yet."""
    calls = _fake_streams(monkeypatch, {"claude-sonnet-5-5": [], "gemini-4-hydrogen": ["ok"]})
    ws = writer.WriterStream(prompt="p", system="s", max_tokens=100)
    assert _collect(ws.stream()) == ["ok"]
    assert calls == ["claude-sonnet-5-5", "gemini-4-hydrogen"] and ws.model == "gemini-4-hydrogen"


def test_stream_raises_when_every_writer_is_empty(monkeypatch, sonnet_with_fallback):
    _fake_streams(monkeypatch, {"claude-sonnet-5-5": [], "gemini-4-hydrogen": [""]})
    with pytest.raises(writer.EmptyAnswer):
        _collect(writer.WriterStream(prompt="p", system="s", max_tokens=100).stream())


def test_write_falls_back_on_an_empty_answer(monkeypatch, sonnet_with_fallback):
    async def empty(**kw):
        return "  "

    async def fake_gemini(**kw):
        return "fallback answer"

    monkeypatch.setattr(writer.anthropic_provider, "generate", empty)
    monkeypatch.setattr(writer.llm_provider, "generate", fake_gemini)
    assert asyncio.run(writer.write("p", "sys", 1000)) == ("fallback answer", "gemini-4-hydrogen")


def test_write_without_fallback_raises_instead_of_swapping_writers(monkeypatch, sonnet_with_fallback):
    """Eval capture: a failure must surface (and be retried), never become a Gemini answer."""
    gemini_called = []

    async def boom(**kw):
        raise RuntimeError("Anthropic API error 529: overloaded")

    async def fake_gemini(**kw):
        gemini_called.append(1)
        return "x"

    monkeypatch.setattr(writer.anthropic_provider, "generate", boom)
    monkeypatch.setattr(writer.llm_provider, "generate", fake_gemini)
    with pytest.raises(RuntimeError, match="529"):
        asyncio.run(writer.write("p", "sys", 1000, fallback=False))
    assert gemini_called == []


def test_primary_out_of_money_alerts_even_when_the_fallback_answers(
        monkeypatch, sonnet_with_fallback, caplog):
    from src.core.provider_errors import http_error
    broke = http_error("anthropic", "Anthropic API error", 400,
                       "Your credit balance is too low to access the Anthropic API.")
    _fake_streams(monkeypatch, {"claude-sonnet-5-5": broke, "gemini-4-hydrogen": ["ok"]})
    w = writer.WriterStream(prompt="p", system="s", max_tokens=10)

    async def run():
        return [t async for t in w.stream()]

    with caplog.at_level("CRITICAL"):
        assert asyncio.run(run()) == ["ok"]  # the visitor still gets an answer...
    # ...and the owner still gets a line to alert on
    assert any("PROVIDER BUDGET EXHAUSTED (anthropic, writer claude-sonnet-5-5)" in r.message
               for r in caplog.records if r.levelname == "CRITICAL")


def test_error_trace_names_the_last_model_tried(monkeypatch, sonnet_with_fallback):
    _fake_streams(monkeypatch, {"claude-sonnet-5-5": RuntimeError("down"),
                                "gemini-4-hydrogen": RuntimeError("also down")})
    ws = writer.WriterStream(prompt="p", system="s", max_tokens=100)
    result = StreamingRAGResult(
        chunks=[], query="q", rewritten_query=None, prompt_sent="p", retrieval_time_ms=0.0,
        embedding_time_ms=0.0, rerank_time_ms=0.0, model=ws.model, grounded=False, stream=None)
    result.stream = rag_pipeline._relay(ws, result)
    with pytest.raises(RuntimeError, match="also down"):
        _collect(result.stream)
    assert result.model == "gemini-4-hydrogen"


def test_eval_capture_turns_the_fallback_off_and_retries_overloaded(monkeypatch):
    from src.core.eval import runner

    calls = []

    async def fake_rag_query(query, category=None, writer_fallback=True):
        calls.append(writer_fallback)
        if len(calls) == 1:
            raise RuntimeError("Anthropic API error 529: overloaded")
        return "result"

    async def no_sleep(_):
        pass

    monkeypatch.setattr(rag_pipeline, "rag_query", fake_rag_query)
    monkeypatch.setattr(runner.asyncio, "sleep", no_sleep)
    assert asyncio.run(runner._rag_query_with_retry("q")) == "result"
    assert calls == [False, False]
