"""Anthropic Messages API provider.

Entry points, each one request with an optional system prompt:
  - `generate`: free text, optional chat history. The eval judge (Claude judges) and the
    answer writer's non-streaming path (src/core/writer.py, eval fixture capture).
  - `generate_stream`: free text streamed as it is written. The chat's answer writer.
  - `generate_structured`: JSON constrained to a schema, thinking off. Used on the
    chat path by the retrieval query rewriter (src/core/query_rewriter.py).

Thinking is left on (adaptive) for free text; `effort` sets how much. Thinking blocks
are never returned to callers, only text.
"""

import json
import logging
from collections.abc import AsyncGenerator

import httpx

from src.core.provider_errors import ProviderError, ProviderKind, http_error
from src.utils.config import config

logger = logging.getLogger(__name__)

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

# Shared client — reuses TCP connections across calls.
# Cleaned up via FastAPI lifespan hook in app.py.
# 180 s: a judge call at high effort can think for a while before answering.
client = httpx.AsyncClient(timeout=180.0)

# The answer stream sends few bytes while the model thinks (thinking text is omitted by
# default), so allow a long gap between bytes. Sonnet 5.5 at medium: ~5s median to the
# first word, 8s max on 10 questions; 120s leaves a wide margin for the tail.
STREAM_TIMEOUT = httpx.Timeout(60.0, read=120.0)


_STREAM_ERROR_KINDS: dict[str, ProviderKind] = {
    "billing_error": "budget",
    "overloaded_error": "unavailable",
    "api_error": "unavailable",
    "rate_limit_error": "unavailable",
    "timeout_error": "unavailable",
}


class AnthropicRefusal(RuntimeError):
    """The model declined (stop_reason "refusal"). Not retryable as-is; the answer
    writer falls back to another model."""


def _headers() -> dict:
    return {
        "x-api-key": config.ANTHROPIC_API_KEY,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }


def _messages(prompt: str, history: list[dict] | None) -> list[dict]:
    """Chat history (role user|assistant, content) + the prompt as the final user turn.

    The API requires the first message to be from the user; a leading assistant turn
    (never expected, but cheap to guard) is dropped. Consecutive same-role turns are
    allowed: the API merges them.
    """
    turns = [{"role": m["role"], "content": m["content"]} for m in (history or [])
             if m.get("role") in ("user", "assistant") and m.get("content")]
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    return turns + [{"role": "user", "content": prompt}]


def _check_stop(stop_reason: str | None, model: str, max_tokens: int) -> None:
    if stop_reason == "refusal":
        raise AnthropicRefusal(f"{model} declined to answer (stop_reason=refusal)")
    if stop_reason == "max_tokens":
        logger.warning(f"{model} stopped at max_tokens={max_tokens}: answer truncated")


DEFAULT_MODEL = "claude-haiku-5-5"


async def generate(
    prompt: str,
    system: str | None = None,
    temperature: float | None = None,
    max_tokens: int = 8192,
    model: str = DEFAULT_MODEL,
    effort: str | None = None,
    json_schema: dict | None = None,
    messages: list[dict] | None = None,
) -> str:
    """Generate a full response from the Anthropic Messages API.

    `messages` is optional chat history (role user|assistant, content) sent before the
    prompt. `temperature` is sent only when not None. Current Claude models (Haiku 5.5,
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
    Raises AnthropicRefusal if the model declines; logs a warning if the answer hit
    max_tokens.
    """
    if not config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not configured")

    payload: dict = {
        "model": model,
        "max_tokens": max_tokens,  # required by the Messages API
        "messages": _messages(prompt, messages),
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

    response = await client.post(ANTHROPIC_URL, headers=_headers(), json=payload)

    if response.status_code != 200:
        raise http_error("anthropic", "Anthropic API error", response.status_code, response.text)

    data = response.json()
    _check_stop(data.get("stop_reason"), model, max_tokens)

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


async def generate_stream(
    prompt: str,
    system: str | None = None,
    max_tokens: int = 8192,
    model: str = DEFAULT_MODEL,
    effort: str | None = None,
    messages: list[dict] | None = None,
) -> AsyncGenerator[str, None]:
    """Stream the answer text as it is written (the chat's answer writer).

    Same request as `generate` (free text, adaptive thinking, `effort`, optional history)
    with stream=true. Yields only text deltas; thinking and signature deltas are skipped.
    Raises RuntimeError on a non-200 response, an `error` event mid-stream (e.g.
    overloaded), or a stream that ends without `message_stop` (connection cut: the
    answer is incomplete); AnthropicRefusal if the model declines. A max_tokens stop
    is logged.
    """
    if not config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not configured")

    payload: dict = {
        "model": model,
        "max_tokens": max_tokens,
        "stream": True,
        "messages": _messages(prompt, messages),
    }
    if effort:
        payload["output_config"] = {"effort": effort}
    if system:
        payload["system"] = system

    async with client.stream("POST", ANTHROPIC_URL, headers=_headers(), json=payload,
                             timeout=STREAM_TIMEOUT) as response:
        if response.status_code != 200:
            body = await response.aread()
            raise http_error("anthropic", "Anthropic API error", response.status_code,
                             body.decode()[:500])

        stop_reason = None
        finished = False
        usage: dict = {}
        async for line in response.aiter_lines():
            if not line.startswith("data: "):
                continue
            try:
                event = json.loads(line[len("data: "):])
            except json.JSONDecodeError:
                logger.debug(f"Skipped non-JSON SSE line: {line[:100]}")
                continue
            kind = event.get("type")
            if kind == "content_block_delta":
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    yield delta["text"]
            elif kind == "message_start":
                usage.update((event.get("message") or {}).get("usage") or {})
            elif kind == "message_delta":
                stop_reason = (event.get("delta") or {}).get("stop_reason") or stop_reason
                usage.update(event.get("usage") or {})
            elif kind == "message_stop":
                finished = True
            elif kind == "error":
                err = event.get("error") or {}
                detail = f"{err.get('type')}: {err.get('message')}"
                # A mid-stream error carries a type, not a status.
                err_kind = _STREAM_ERROR_KINDS.get(err.get("type"), "error")
                raise ProviderError(f"Anthropic stream error: {detail}", provider="anthropic",
                                    status=None, kind=err_kind)

    if not finished:
        raise ProviderError(
            f"Anthropic stream ended without message_stop ({model}): answer incomplete",
            provider="anthropic", status=None, kind="unavailable")
    _check_stop(stop_reason, model, max_tokens)
    logger.info(
        f"Anthropic stream ({model}{', effort ' + effort if effort else ''}): "
        f"{usage.get('input_tokens', '?')} input tokens, {usage.get('output_tokens', '?')} output tokens"
    )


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
        headers=_headers(),
        json=payload,
        **({"timeout": timeout_s} if timeout_s is not None else {}),
    )
    if response.status_code != 200:
        raise http_error("anthropic", "Anthropic API error", response.status_code,
                         response.text[:300])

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
