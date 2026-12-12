"""Offline unit tests for the Gemini payload builder.

Guards the thinking control on `_build_gemini_payload`. Query rewriting and
auto-titling are mechanical tasks run with a small `max_tokens`; if thinking is
left on, hidden thinking tokens exhaust the budget and truncate the visible
output (observed in production on Gemini 2.5: a follow-up rewrite was cut off
before the word "sleep", silently corrupting retrieval; observed on 4 Hydrogen:
default thinking consumed all 256 tokens and returned an EMPTY reply).

Current Gemini models take `thinkingLevel`, not the 2.5-era `thinkingBudget`:
3.5 Flash-Lite rejects `thinkingBudget` with a 400 and 4 Hydrogen silently
ignores it (probed live 2026-12-02). These tests lock in that the builder only
ever emits `thinkingLevel`.
"""

import pytest

from src.core.llm_provider import _build_gemini_payload, _gemini_headers, _gemini_url
from src.utils.config import config


def test_thinking_level_omitted_by_default():
    """Callers that don't pass thinking_level get no thinkingConfig (model default)."""
    payload = _build_gemini_payload("hello")
    assert "thinkingConfig" not in payload["generationConfig"]


def test_empty_thinking_level_omits_thinking_config():
    """An empty env value (LLM_THINKING_LEVEL="") means 'model default', not an invalid level."""
    payload = _build_gemini_payload("hello", thinking_level="")
    assert "thinkingConfig" not in payload["generationConfig"]


def test_thinking_level_passthrough():
    payload = _build_gemini_payload("hello", thinking_level="minimal")
    assert payload["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}


def test_never_emits_thinking_budget():
    """The rejected/ignored 2.5-era field must never be sent."""
    for level in (None, "", "minimal", "low", "medium", "high"):
        payload = _build_gemini_payload("hello", thinking_level=level)
        assert "thinkingBudget" not in str(payload)


def test_max_tokens_and_temperature_still_set_with_thinking_config():
    """Adding thinkingConfig must not drop the existing generationConfig fields."""
    payload = _build_gemini_payload(
        "hello", temperature=0.0, max_tokens=512, thinking_level="minimal"
    )
    gc = payload["generationConfig"]
    assert gc["temperature"] == 0.0
    assert gc["maxOutputTokens"] == 512
    assert gc["thinkingConfig"] == {"thinkingLevel": "minimal"}


def test_default_config_pins_distinct_roles():
    """Generator, fast-path, and judge are separately pinned, each with a level.

    The judge being its own setting is the point: the Dec 2026 gemini-2.5-flash
    reroute silently swapped generator AND judge together because the judge
    defaulted to LLM_MODEL.
    """
    for level in (
        config.LLM_THINKING_LEVEL,
        config.LLM_FAST_THINKING_LEVEL,
        config.JUDGE_THINKING_LEVEL,
    ):
        assert level in {"", "minimal", "low", "medium", "high", "xhigh"}
    assert config.JUDGE_MODEL  # never falls back to LLM_MODEL implicitly


def test_judge_and_writer_are_different_model_families():
    """A judge can favour answers from its own model family (measured: on the same Sonnet
    answers a Haiku judge was 2-3.5 points more favourable than a Hydrogen judge), and the
    fallback writer must not depend on the same provider as the writer."""
    def family(model: str) -> str:
        return model.split("-")[0]

    assert family(config.JUDGE_MODEL) != family(config.LLM_MODEL)
    assert family(config.LLM_FALLBACK_MODEL) != family(config.LLM_MODEL)
    assert config.LLM_EFFORT in {"low", "medium", "high", "xhigh", "max"}


def test_gemini_provider_refuses_a_claude_model():
    with pytest.raises(ValueError, match="Gemini-only"):
        _gemini_url(model="claude-sonnet-5-5")


def test_api_key_never_in_url(monkeypatch):
    """The key must ride in a header: httpx logs request URLs at INFO level."""
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "SECRET-KEY-123")
    for stream in (False, True):
        url = _gemini_url(stream=stream, model="gemini-4-hydrogen")
        assert "SECRET-KEY-123" not in url
        assert "key=" not in url
    assert _gemini_headers()["x-goog-api-key"] == "SECRET-KEY-123"


# --- Flex tier (eval only) ---------------------------------------------------

import asyncio  # noqa: E402

import httpx  # noqa: E402

from src.core import llm_provider  # noqa: E402

GEMINI = "gemini-4-hydrogen"  # llm_provider is Gemini-only; the writer default is Claude


def _ok(text="hi"):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}],
                                     "usageMetadata": {}})


def test_payload_builder_never_sets_a_tier():
    """The tier is added only by generate(); the shared builder (also used by the
    streaming chat path) must never carry it."""
    assert "service_tier" not in _build_gemini_payload("hello")


def test_standard_tier_sends_no_service_tier(monkeypatch):
    sent = {}

    async def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(json=json, timeout=timeout)
        return _ok()

    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")  # CI has no key
    monkeypatch.setattr(config, "GEMINI_SERVICE_TIER", "")
    monkeypatch.setattr(llm_provider.client, "post", fake_post)
    assert asyncio.run(llm_provider.generate("q", model=GEMINI)) == "hi"
    assert "service_tier" not in sent["json"] and sent["timeout"] is None


def test_flex_sets_tier_long_timeout_and_retries_shed_requests(monkeypatch):
    calls = []

    async def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((json.get("service_tier"), timeout))
        return httpx.Response(503, text="busy") if len(calls) < 3 else _ok("done")

    async def no_sleep(_):
        return None

    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")  # CI has no key
    monkeypatch.setattr(config, "GEMINI_SERVICE_TIER", "flex")
    monkeypatch.setattr(llm_provider.client, "post", fake_post)
    monkeypatch.setattr(llm_provider.asyncio, "sleep", no_sleep)
    assert asyncio.run(llm_provider.generate("q", model=GEMINI)) == "done"
    assert calls == [("flex", llm_provider.FLEX_TIMEOUT_S)] * 3


def test_flex_gives_up_after_retries(monkeypatch):
    async def fake_post(url, headers=None, json=None, timeout=None):
        return httpx.Response(503, text="busy")

    async def no_sleep(_):
        return None

    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")  # CI has no key
    monkeypatch.setattr(config, "GEMINI_SERVICE_TIER", "flex")
    monkeypatch.setattr(llm_provider.client, "post", fake_post)
    monkeypatch.setattr(llm_provider.asyncio, "sleep", no_sleep)
    try:
        asyncio.run(llm_provider.generate("q", model=GEMINI))
    except RuntimeError as e:
        assert "503" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


# --- truncation warning + stream timeout --------------------------------------------


def test_generate_warns_when_answer_hits_max_tokens(monkeypatch, caplog):
    async def fake_post(url, headers=None, json=None, timeout=None):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "cut"}]},
                                                         "finishReason": "MAX_TOKENS"}],
                                         "usageMetadata": {}})

    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(config, "GEMINI_SERVICE_TIER", "")
    monkeypatch.setattr(llm_provider.client, "post", fake_post)
    with caplog.at_level("WARNING"):
        assert asyncio.run(llm_provider.generate("q", max_tokens=50, model=GEMINI)) == "cut"
    assert "truncated" in caplog.text


class _FakeStream:
    def __init__(self, lines):
        self.status_code = 200
        self._lines = lines

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        for line in self._lines:
            yield line


def _sse(chunk: dict) -> str:
    import json as _json
    return "data: " + _json.dumps(chunk)


def test_stream_uses_long_read_timeout_skips_thoughts_and_warns_on_truncation(monkeypatch, caplog):
    seen = {}
    lines = [
        _sse({"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}]}}]}),
        _sse({"candidates": [{"content": {"parts": [{"text": "Hello "}]}}]}),
        _sse({"candidates": [{"content": {"parts": [{"text": "wor"}]}, "finishReason": "MAX_TOKENS"}]}),
    ]

    def fake_stream(method, url, headers=None, json=None, timeout=None):
        seen["timeout"] = timeout
        return _FakeStream(lines)

    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(llm_provider.client, "stream", fake_stream)

    async def collect():
        return [t async for t in llm_provider.generate_stream("q", max_tokens=50, model=GEMINI)]

    with caplog.at_level("WARNING"):
        assert asyncio.run(collect()) == ["Hello ", "wor"]
    assert seen["timeout"] is llm_provider.STREAM_TIMEOUT
    assert seen["timeout"].read >= 120
    assert "truncated" in caplog.text


def test_stream_without_truncation_does_not_warn(monkeypatch, caplog):
    lines = [_sse({"candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}]})]
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")
    monkeypatch.setattr(llm_provider.client, "stream", lambda *a, **kw: _FakeStream(lines))

    async def collect():
        return [t async for t in llm_provider.generate_stream("q", model=GEMINI)]

    with caplog.at_level("WARNING"):
        assert asyncio.run(collect()) == ["ok"]
    assert "truncated" not in caplog.text
