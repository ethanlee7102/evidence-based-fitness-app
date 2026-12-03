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


def test_api_key_never_in_url(monkeypatch):
    """The key must ride in a header: httpx logs request URLs at INFO level."""
    monkeypatch.setattr(config, "GOOGLE_API_KEY", "SECRET-KEY-123")
    for stream in (False, True):
        url = _gemini_url(stream=stream, model="gemini-4-hydrogen")
        assert "SECRET-KEY-123" not in url
        assert "key=" not in url
    assert _gemini_headers()["x-goog-api-key"] == "SECRET-KEY-123"
