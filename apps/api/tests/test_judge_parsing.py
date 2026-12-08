"""Offline unit tests for the judge TRANSPORT layer (`src/core/eval/judge.py`).

These exercise the pure, deterministic plumbing shared by every judge call — no
API keys, no network:

- the 429+5xx retry classifier (incl. Anthropic's 529 overloaded),
- the markdown-fence-stripping JSON extractor,
- the claude-* / gemini-* provider dispatch in `_generate_with_retry`.

The metric-specific parsing (per-fact / per-chunk / per-claim bijection, AP, the
error-not-synthesize behaviour) is tested in `test_binary_judge_parsing.py`.

Intentionally NOT marked `eval` — they must run in CI under `pytest -m "not eval"`.
"""

import asyncio

import pytest

from src.core.eval.judge import (
    JudgeParseError,
    _extract_json_block,
    _generate_with_retry,
    _is_retryable_error,
)
from src.utils.config import config

# --- _is_retryable_error -----------------------------------------------------


@pytest.mark.parametrize(
    "err,expected",
    [
        ("Gemini API error 429: rate limited", True),
        ("Anthropic API error 500: internal", True),
        ("Gemini API error 503: unavailable", True),
        ("Anthropic API error 529: overloaded", True),  # the case the old check missed
        ("Gemini API error 200: ok", False),
        ("Anthropic API error 400: bad request", False),
        ("Gemini API error 404: not found", False),
        ("some unrelated error with no status code", False),
        ("", False),
    ],
)
def test_is_retryable_error(err, expected):
    assert _is_retryable_error(err) is expected


# --- _extract_json_block -----------------------------------------------------


def test_extract_json_block_plain():
    assert _extract_json_block('{"score": 5}') == '{"score": 5}'


def test_extract_json_block_strips_json_fence():
    raw = '```json\n{"score": 4, "reasoning": "ok"}\n```'
    assert _extract_json_block(raw) == '{"score": 4, "reasoning": "ok"}'


def test_extract_json_block_strips_bare_fence():
    raw = '```\n{"score": 3}\n```'
    assert _extract_json_block(raw) == '{"score": 3}'


def test_extract_json_block_grabs_object_amid_prose():
    raw = 'Here is my evaluation: {"score": 2, "reasoning": "weak"} — done.'
    assert _extract_json_block(raw) == '{"score": 2, "reasoning": "weak"}'


def test_extract_json_block_raises_when_absent():
    with pytest.raises(JudgeParseError):
        _extract_json_block("no json here at all")


# --- provider dispatch in _generate_with_retry -------------------------------


def test_dispatch_routes_claude_to_anthropic(monkeypatch):
    """claude-* model IDs must route to the Anthropic provider."""
    calls = {"anthropic": 0, "gemini": 0}

    async def fake_anthropic(**kwargs):
        calls["anthropic"] += 1
        assert kwargs["model"] == "claude-haiku-5-5"
        # Current Claude models 400 on temperature; the judge must not send it.
        assert "temperature" not in kwargs
        return "anthropic-response"

    async def fake_gemini(**kwargs):
        calls["gemini"] += 1
        return "gemini-response"

    monkeypatch.setattr("src.core.anthropic_provider.generate", fake_anthropic)
    monkeypatch.setattr("src.core.llm_provider.generate", fake_gemini)

    out = asyncio.run(
        _generate_with_retry("p", "sys", judge_model="claude-haiku-5-5")
    )
    assert out == "anthropic-response"
    assert calls == {"anthropic": 1, "gemini": 0}


def test_dispatch_routes_gemini_model_to_gemini(monkeypatch):
    calls = {"anthropic": 0, "gemini": 0}

    async def fake_anthropic(**kwargs):
        calls["anthropic"] += 1
        return "anthropic-response"

    async def fake_gemini(**kwargs):
        calls["gemini"] += 1
        assert kwargs["model"] == "gemini-4-hydrogen"
        assert kwargs["thinking_level"] == config.JUDGE_THINKING_LEVEL
        return "gemini-response"

    monkeypatch.setattr("src.core.anthropic_provider.generate", fake_anthropic)
    monkeypatch.setattr("src.core.llm_provider.generate", fake_gemini)

    out = asyncio.run(
        _generate_with_retry("p", "sys", judge_model="gemini-4-hydrogen")
    )
    assert out == "gemini-response"
    assert calls == {"anthropic": 0, "gemini": 1}


def test_dispatch_defaults_none_to_gemini(monkeypatch):
    """judge_model=None falls back to the default Gemini judge, not Anthropic."""
    calls = {"anthropic": 0, "gemini": 0}

    async def fake_anthropic(**kwargs):
        calls["anthropic"] += 1
        return "anthropic-response"

    async def fake_gemini(**kwargs):
        calls["gemini"] += 1
        # Falls back to the PINNED judge, not the generator model.
        assert kwargs["model"] == config.JUDGE_MODEL
        return "gemini-response"

    monkeypatch.setattr("src.core.anthropic_provider.generate", fake_anthropic)
    monkeypatch.setattr("src.core.llm_provider.generate", fake_gemini)
    monkeypatch.setattr(config, "JUDGE_MODEL", "gemini-judge-pinned")
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-generator-different")

    out = asyncio.run(_generate_with_retry("p", "sys", judge_model=None))
    assert out == "gemini-response"
    assert calls["anthropic"] == 0
    assert calls["gemini"] == 1


def test_claude_judge_passes_configured_effort(monkeypatch):
    seen = {}

    async def fake_anthropic(**kwargs):
        seen.update(kwargs)
        return "ok"

    monkeypatch.setattr("src.core.anthropic_provider.generate", fake_anthropic)
    monkeypatch.setattr(config, "JUDGE_EFFORT", "high")
    asyncio.run(_generate_with_retry("p", "sys", judge_model="claude-haiku-5-5"))
    assert seen["effort"] == "high"
    monkeypatch.setattr(config, "JUDGE_EFFORT", "")
    asyncio.run(_generate_with_retry("p", "sys", judge_model="claude-haiku-5-5"))
    assert seen["effort"] is None  # model default


def test_anthropic_payload_effort(monkeypatch):
    import httpx

    from src.core import anthropic_provider

    sent = {}

    async def fake_post(url, headers=None, json=None):
        sent.update(json)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "x"}], "usage": {}})

    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(anthropic_provider.client, "post", fake_post)
    asyncio.run(anthropic_provider.generate("p", effort="medium"))
    assert sent["output_config"] == {"effort": "medium"}
    sent.clear()
    asyncio.run(anthropic_provider.generate("p"))
    assert "output_config" not in sent and "temperature" not in sent


def test_schema_sent_to_claude_only(monkeypatch):
    seen = {}

    async def fake_anthropic(**kwargs):
        seen["claude"] = kwargs.get("json_schema")
        return "{}"

    async def fake_gemini(**kwargs):
        seen["gemini_kwargs"] = set(kwargs)
        return "{}"

    monkeypatch.setattr("src.core.anthropic_provider.generate", fake_anthropic)
    monkeypatch.setattr("src.core.llm_provider.generate", fake_gemini)
    schema = {"type": "object"}
    asyncio.run(_generate_with_retry("p", "s", judge_model="claude-haiku-5-5", json_schema=schema))
    asyncio.run(_generate_with_retry("p", "s", judge_model="gemini-4-hydrogen", json_schema=schema))
    assert seen["claude"] == schema
    assert "json_schema" not in seen["gemini_kwargs"]  # Gemini request unchanged


def test_judge_schemas_are_valid_and_strict():
    from src.core.eval.binary_judge import (
        FAITHFULNESS_SCHEMA,
        GATE_SCHEMA,
        chunk_schema,
        coverage_schema,
        recall_schema,
    )

    def walk(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
            for v in s["properties"].values():
                walk(v)
        if s.get("type") == "array":
            walk(s["items"])

    for s in (recall_schema(3), chunk_schema(10), FAITHFULNESS_SCHEMA, GATE_SCHEMA,
              coverage_schema(2, 1), coverage_schema(0, 2), coverage_schema(3, 0)):
        walk(s)
    assert recall_schema(3)["properties"]["verdicts"]["items"]["properties"]["fact_index"]["enum"] == [1, 2, 3]
    assert set(coverage_schema(0, 2)["properties"]) == {"asks"}


def test_anthropic_payload_merges_effort_and_schema(monkeypatch):
    import httpx

    from src.core import anthropic_provider

    sent = {}

    async def fake_post(url, headers=None, json=None):
        sent.update(json)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "{}"}], "usage": {}})

    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(anthropic_provider.client, "post", fake_post)
    asyncio.run(anthropic_provider.generate("p", effort="medium", json_schema={"type": "object"}))
    assert sent["output_config"] == {"effort": "medium",
                                     "format": {"type": "json_schema", "schema": {"type": "object"}}}


def test_schemas_put_reasoning_before_verdict():
    from src.core.eval.binary_judge import FAITHFULNESS_SCHEMA, GATE_SCHEMA, coverage_schema

    def order(s):
        return list(s["properties"])

    item = coverage_schema(2, 1)["properties"]["facts"]["items"]
    assert order(item) == ["fact_index", "reasoning", "conveyed"]
    assert order(FAITHFULNESS_SCHEMA["properties"]["claims"]["items"]) == ["claim", "reasoning", "supported"]
    assert order(GATE_SCHEMA) == ["reasoning", "addresses_question"]
