import asyncio
import json
import logging
from collections.abc import AsyncGenerator

import httpx

from src.core.provider_errors import http_error
from src.utils.config import config

logger = logging.getLogger(__name__)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Shared client — reuses TCP connections across calls.
# Cleaned up via FastAPI lifespan hook in app.py.
client = httpx.AsyncClient(timeout=60.0)

# The chat's answer stream sends no bytes while the model thinks (thought parts are
# not requested), so a 60s read timeout could kill a slow first token. Medium thinking
# measured ~15s median, 18s max; 120s leaves a wide margin for the tail.
STREAM_TIMEOUT = httpx.Timeout(60.0, read=120.0)


def _warn_if_truncated(finish_reason: str | None, max_tokens: int) -> None:
    """Thinking shares maxOutputTokens with the answer: a MAX_TOKENS stop means the
    visible answer was cut off. Log it loudly instead of passing it off as complete."""
    if finish_reason == "MAX_TOKENS":
        logger.warning(f"Gemini stopped at max_tokens={max_tokens}: answer truncated")

# Flex tier (config.GEMINI_SERVICE_TIER == "flex", eval only): a call can take 1-15 min and
# may be shed with 429/503 under load, and nothing falls back to standard automatically.
# So flex calls get a long timeout and their own retries with long backoff.
FLEX_TIMEOUT_S = 900.0
FLEX_RETRY_DELAYS_S = (30.0, 60.0, 120.0, 240.0)
_FLEX_RETRY_STATUS = {429, 500, 502, 503, 504}


def _gemini_url(stream: bool = False, model: str | None = None) -> str:
    """Build the Gemini endpoint URL. The API key is NOT in the URL.

    It travels in the `x-goog-api-key` header (`_gemini_headers`) instead. A
    `?key=` query param leaks the key into any log that records request URLs —
    httpx logs every URL at INFO, so every script that sets INFO logging was
    printing the key in plain text.
    """
    model = model or config.LLM_MODEL
    if model.startswith("claude-"):
        # The writer default (LLM_MODEL) may be a Claude model: Gemini callers must
        # name their model, and the answer writer goes through src/core/writer.py.
        raise ValueError(f"llm_provider is Gemini-only; got model {model!r}")
    if stream:
        return f"{GEMINI_BASE_URL}/{model}:streamGenerateContent?alt=sse"
    return f"{GEMINI_BASE_URL}/{model}:generateContent"


def _gemini_headers() -> dict:
    return {
        "Content-Type": "application/json",
        "x-goog-api-key": config.GOOGLE_API_KEY,
    }


def _build_gemini_payload(
    prompt: str,
    system: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    messages: list[dict] | None = None,
    thinking_level: str | None = None,
) -> dict:
    """Build the request body for Gemini.

    Args:
        prompt: The current user message (always appended as final turn).
        system: Optional system instruction (sent via system_instruction field).
        temperature: Sampling temperature.
        max_tokens: Max output tokens. NOTE: on Gemini thinking models this
            budget is shared with hidden thinking tokens, which are spent first —
            a small max_tokens can be exhausted by thinking and truncate the visible
            output (observed: Hydrogen at default thinking returned an EMPTY reply
            at 256 tokens). Use a low/minimal thinking_level for mechanical tasks.
        messages: Optional conversation history. Each dict has "role" ("user"|"assistant")
            and "content". Gemini requires strict user/model alternation — caller must
            ensure this.
        thinking_level: If set, sent as generationConfig.thinkingConfig.thinkingLevel
            ("minimal" | "low" | "medium" | "high" | "xhigh" — supported values are
            model-dependent: 3.5 Flash-Lite accepts "minimal" (= no thinking),
            4 Hydrogen rejects it and bottoms out at "low"). None or "" omits
            thinkingConfig and leaves the model default — which on Hydrogen is
            heavy thinking, so production callers should always pass a level.
            Replaces the Gemini 2.5 `thinkingBudget`, which current models reject
            (3.5 Flash-Lite: 400) or silently ignore (4 Hydrogen).
    """
    # Build contents from history + current prompt
    if messages:
        role_map = {"assistant": "model", "user": "user"}
        contents = [
            {"role": role_map[msg["role"]], "parts": [{"text": msg["content"]}]}
            for msg in messages
        ]
        contents.append({"role": "user", "parts": [{"text": prompt}]})

        # Warn if roles don't alternate (Gemini will 400)
        for i in range(1, len(contents)):
            if contents[i]["role"] == contents[i - 1]["role"]:
                logger.warning(
                    f"Non-alternating roles at position {i-1}/{i} "
                    f"({contents[i-1]['role']}/{contents[i]['role']}) — "
                    "Gemini may reject this request"
                )
                break
    else:
        contents = [{"role": "user", "parts": [{"text": prompt}]}]

    generation_config: dict = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    if thinking_level:
        generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

    payload: dict = {
        "contents": contents,
        "generationConfig": generation_config,
    }

    if system:
        payload["system_instruction"] = {
            "parts": [{"text": system}],
        }

    return payload


async def _post_flex(url: str, payload: dict) -> httpx.Response:
    """POST on the flex tier: long timeout, and retries with long backoff on shed/overload
    statuses and timeouts. Returns the last response (the caller raises on non-200)."""
    for attempt, delay in enumerate((*FLEX_RETRY_DELAYS_S, None)):
        try:
            response = await client.post(
                url, headers=_gemini_headers(), json=payload, timeout=FLEX_TIMEOUT_S
            )
            if response.status_code not in _FLEX_RETRY_STATUS or delay is None:
                return response
            reason = f"HTTP {response.status_code}"
        except httpx.TimeoutException as e:
            if delay is None:
                raise
            reason = type(e).__name__
        logger.warning(f"Gemini flex call failed ({reason}), retry {attempt + 1} in {delay:.0f}s")
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


async def generate(
    prompt: str,
    system: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    messages: list[dict] | None = None,
    model: str | None = None,
    thinking_level: str | None = None,
) -> str:
    """Generate a full response (non-streaming).

    Used by the eval pipeline where we just need the final answer.

    `model` overrides `config.LLM_MODEL` for a single call — used by the eval
    judge dispatcher to select a specific Gemini variant. Cross-family judging
    (Claude) is routed to `anthropic_provider.generate` upstream, not here.

    `thinking_level` sets Gemini thinking depth (see `_build_gemini_payload`) —
    pass "minimal" for mechanical, non-reasoning calls on a model that supports it
    so hidden thinking can't exhaust `max_tokens` and truncate the output.
    """
    if config.LLM_PROVIDER != "google":
        raise NotImplementedError(f"LLM provider '{config.LLM_PROVIDER}' not yet supported")

    if not config.GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY not configured")

    payload = _build_gemini_payload(
        prompt, system, temperature, max_tokens, messages, thinking_level
    )
    flex = config.GEMINI_SERVICE_TIER == "flex"
    if flex:
        payload["service_tier"] = "flex"
        response = await _post_flex(_gemini_url(stream=False, model=model), payload)
    else:
        response = await client.post(
            _gemini_url(stream=False, model=model),
            headers=_gemini_headers(),
            json=payload,
        )

    if response.status_code != 200:
        raise http_error("google", "Gemini API error", response.status_code, response.text)

    data = response.json()
    parts = data["candidates"][0]["content"]["parts"]
    _warn_if_truncated(data["candidates"][0].get("finishReason"), max_tokens)

    # Thinking models can include thought parts (thought: true) — skip them
    text_parts = [p["text"] for p in parts if "text" in p and not p.get("thought")]
    if not text_parts:
        # Fallback: take any part with text
        text_parts = [p["text"] for p in parts if "text" in p]
    text = "".join(text_parts)

    usage = data.get("usageMetadata", {})
    thoughts = usage.get("thoughtsTokenCount", 0)
    log_msg = (
        f"LLM generate: {usage.get('promptTokenCount', '?')} prompt tokens, "
        f"{usage.get('candidatesTokenCount', '?')} completion tokens"
    )
    if thoughts:
        log_msg += f" ({thoughts} thinking tokens)"
    logger.info(log_msg)

    return text


async def generate_stream(
    prompt: str,
    system: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    messages: list[dict] | None = None,
    model: str | None = None,
    thinking_level: str | None = None,
) -> AsyncGenerator[str, None]:
    """Stream response tokens as they're generated.

    Used by the chat UI for real-time typing effect.
    Yields text chunks parsed from Gemini's SSE events. `model` / `thinking_level`
    behave as in `generate`.
    """
    if config.LLM_PROVIDER != "google":
        raise NotImplementedError(f"LLM provider '{config.LLM_PROVIDER}' not yet supported")

    if not config.GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY not configured")

    async with client.stream(
        "POST",
        _gemini_url(stream=True, model=model),
        headers=_gemini_headers(),
        json=_build_gemini_payload(
            prompt, system, temperature, max_tokens, messages, thinking_level
        ),
        timeout=STREAM_TIMEOUT,
    ) as response:
        if response.status_code != 200:
            body = await response.aread()
            raise http_error("google", "Gemini API error", response.status_code, body.decode())

        finish_reason = None
        async for line in response.aiter_lines():
            # SSE format: "data: {json}\n\n"
            if not line.startswith("data: "):
                continue

            json_str = line[len("data: "):]
            try:
                chunk = json.loads(json_str)
            except json.JSONDecodeError:
                logger.debug(f"Skipped non-JSON SSE line: {json_str[:100]}")
                continue

            candidates = chunk.get("candidates", [])
            if not candidates:
                continue

            finish_reason = candidates[0].get("finishReason") or finish_reason
            parts = candidates[0].get("content", {}).get("parts", [])
            for part in parts:
                # Skip thinking parts
                if part.get("thought"):
                    continue
                if "text" in part:
                    yield part["text"]

        _warn_if_truncated(finish_reason, max_tokens)
