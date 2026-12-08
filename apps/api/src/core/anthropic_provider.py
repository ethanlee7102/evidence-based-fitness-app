"""Anthropic Messages API provider.

Two narrow entry points, both a single user turn + optional system prompt (no
streaming, no multi-turn history):
  - `generate`: free text. Used by the RAG eval judge for cross-model validation;
    mirrors the Gemini `generate` signature so `judge.py` can dispatch by model-ID prefix.
  - `generate_structured`: JSON constrained to a schema, thinking off. Used on the
    chat path by the retrieval query rewriter (src/core/query_rewriter.py).
"""

import json
import logging

import httpx

from src.utils.config import config

logger = logging.getLogger(__name__)

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

# Shared client — reuses TCP connections across calls.
# Cleaned up via FastAPI lifespan hook in app.py.
# 180 s: a judge call at high effort can think for a while before answering.
client = httpx.AsyncClient(timeout=180.0)


DEFAULT_MODEL = "claude-haiku-5-5"


async def generate(
    prompt: str,
    system: str | None = None,
    temperature: float | None = None,
    max_tokens: int = 8192,
    model: str = DEFAULT_MODEL,
    effort: str | None = None,
    json_schema: dict | None = None,
) -> str:
    """Generate a full response from the Anthropic Messages API.

    `temperature` is sent only when not None. Current Claude models (Haiku 5.5,
    and the 4.6+ families) reject sampling parameters with a 400 ("`temperature`
    is deprecated for this model"); only legacy models like Haiku 4.5 accept it.
    Thinking is left at the model default (adaptive on Haiku 5.5); thinking
    blocks are dropped below, only text blocks are returned. `effort` (low..max), when
    set, is sent as output_config.effort and controls how much the model thinks;
    None leaves the model default (medium on Haiku 5.5). `json_schema`, when set, is sent
    as output_config.format (structured outputs): the reply is guaranteed to be JSON
    matching it, returned here as the raw text.

    Raises ValueError if the API key is unset. On a non-200 response, raises
    RuntimeError with the status code in the message — the eval judge's
    `_generate_with_retry` keys off that code (429 + >=500) to decide retries.
    """
    if not config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not configured")

    payload: dict = {
        "model": model,
        "max_tokens": max_tokens,  # required by the Messages API
        "messages": [{"role": "user", "content": prompt}],
    }
    if temperature is not None:
        payload["temperature"] = temperature
    output_config: dict = {}
    if effort:
        output_config["effort"] = effort
    if json_schema:
        output_config["format"] = {"type": "json_schema", "schema": json_schema}
    if output_config:
        payload["output_config"] = output_config
    if system:
        payload["system"] = system

    response = await client.post(
        ANTHROPIC_URL,
        headers={
            "x-api-key": config.ANTHROPIC_API_KEY,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        },
        json=payload,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Anthropic API error {response.status_code}: {response.text}"
        )

    data = response.json()

    # content is a list of blocks; concatenate the text blocks.
    text = "".join(
        block["text"] for block in data.get("content", []) if block.get("type") == "text"
    )

    usage = data.get("usage", {})
    logger.info(
        f"Anthropic generate ({model}{', effort ' + effort if effort else ''}): "
        f"{usage.get('input_tokens', '?')} input tokens, "
        f"{usage.get('output_tokens', '?')} output tokens"
    )

    return text


async def generate_structured(
    prompt: str,
    schema: dict,
    system: str | None = None,
    max_tokens: int = 1024,
    model: str = DEFAULT_MODEL,
    timeout_s: float | None = None,
) -> dict:
    """Return the model's JSON output, constrained to `schema`, with thinking disabled.

    For short mechanical tasks on the request path (query rewriting): thinking off keeps
    latency low, and structured output removes any need to parse free text.

    Raises ValueError if the API key is unset, RuntimeError on a non-200 response, and
    httpx.TimeoutException past `timeout_s` (default: the client's 60s).
    """
    if not config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not configured")

    payload: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "thinking": {"type": "disabled"},
        "output_config": {"format": {"type": "json_schema", "schema": schema}},
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        payload["system"] = system

    response = await client.post(
        ANTHROPIC_URL,
        headers={
            "x-api-key": config.ANTHROPIC_API_KEY,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        },
        json=payload,
        **({"timeout": timeout_s} if timeout_s is not None else {}),
    )
    if response.status_code != 200:
        raise RuntimeError(f"Anthropic API error {response.status_code}: {response.text[:300]}")

    data = response.json()
    text = "".join(
        block["text"] for block in data.get("content", []) if block.get("type") == "text"
    )
    usage = data.get("usage", {})
    logger.debug(
        f"Anthropic generate_structured ({model}): {usage.get('input_tokens', '?')} in, "
        f"{usage.get('output_tokens', '?')} out"
    )
    return json.loads(text)
