"""The answer writer: one place that picks the model for RAG answers and falls back.

`config.LLM_MODEL` names the writer; its prefix picks the provider (claude-* via the
Anthropic API at `config.LLM_EFFORT`, anything else via Gemini at
`config.LLM_THINKING_LEVEL`). If the writer fails before producing any text (an API
error, an outage, a timeout, a refusal, a missing key, or an empty answer, e.g. thinking
used the whole token budget), the answer is written by `config.LLM_FALLBACK_MODEL`
instead, so the chat keeps working through a provider outage. An empty fallback
disables it, and so does `fallback=False` (eval capture: a run must not mix writers).

A stream that fails after text has been sent is not retried: the user has already seen
part of an answer, and a second model would start over mid-message. The error goes up
to the caller (the chat sends an `error` event and does not save the partial answer).
"""

import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

from src.core import anthropic_provider, llm_provider
from src.core.provider_errors import alert_if_account_problem
from src.utils.config import config

logger = logging.getLogger(__name__)

# Gemini only: Claude models reject sampling parameters. Low for faithfulness to sources.
GEMINI_TEMPERATURE = 0.3


def _is_claude(model: str) -> bool:
    return model.startswith("claude-")


class EmptyAnswer(RuntimeError):
    """The writer finished without any answer text."""


def _models(fallback: bool = True) -> list[str]:
    models = [config.LLM_MODEL]
    alt = config.LLM_FALLBACK_MODEL
    if fallback and alt and alt != config.LLM_MODEL:
        models.append(alt)
    return models


async def _generate_with(model: str, prompt: str, system: str, max_tokens: int,
                         history: list[dict] | None) -> str:
    if _is_claude(model):
        return await anthropic_provider.generate(
            prompt=prompt, system=system, max_tokens=max_tokens, model=model,
            effort=config.LLM_EFFORT or None, messages=history)
    return await llm_provider.generate(
        prompt=prompt, system=system, temperature=GEMINI_TEMPERATURE, max_tokens=max_tokens,
        messages=history, model=model, thinking_level=config.LLM_THINKING_LEVEL)


def _stream_with(model: str, prompt: str, system: str, max_tokens: int,
                 history: list[dict] | None) -> AsyncGenerator[str, None]:
    if _is_claude(model):
        return anthropic_provider.generate_stream(
            prompt=prompt, system=system, max_tokens=max_tokens, model=model,
            effort=config.LLM_EFFORT or None, messages=history)
    return llm_provider.generate_stream(
        prompt=prompt, system=system, temperature=GEMINI_TEMPERATURE, max_tokens=max_tokens,
        messages=history, model=model, thinking_level=config.LLM_THINKING_LEVEL)


async def write(prompt: str, system: str, max_tokens: int,
                history: list[dict] | None = None, fallback: bool = True) -> tuple[str, str]:
    """Write a whole answer. Returns (answer, model that wrote it)."""
    models = _models(fallback)
    for i, model in enumerate(models):
        try:
            answer = await _generate_with(model, prompt, system, max_tokens, history)
            if not answer.strip():
                raise EmptyAnswer(f"{model} returned no answer text")
            return answer, model
        except Exception as e:  # noqa: BLE001 - any failure moves to the fallback
            alert_if_account_problem(e, f"writer {model}")
            if i == len(models) - 1:
                raise
            logger.warning(f"Writer {model} failed ({type(e).__name__}: {str(e)[:200]}); "
                           f"falling back to {models[i + 1]}")
    raise AssertionError("unreachable")


@dataclass
class WriterStream:
    """An answer stream that records which model wrote it.

    Iterate `.stream()` for text. `model` starts as the configured writer and changes
    to the fallback if the writer fails before its first text.
    """

    prompt: str
    system: str
    max_tokens: int
    history: list[dict] | None = None
    model: str = field(default_factory=lambda: config.LLM_MODEL)

    async def stream(self) -> AsyncGenerator[str, None]:
        models = _models()
        for i, model in enumerate(models):
            self.model = model
            sent = False
            try:
                async for text in _stream_with(model, self.prompt, self.system,
                                               self.max_tokens, self.history):
                    if text:
                        sent = True
                        yield text
                if not sent:
                    raise EmptyAnswer(f"{model} streamed no answer text")
                return
            except Exception as e:  # noqa: BLE001 - any failure before text moves on
                # The fallback may answer, so the visitor never sees this: alert here.
                alert_if_account_problem(e, f"writer {model}")
                if sent or i == len(models) - 1:
                    raise
                logger.warning(f"Writer {model} failed before its first text "
                               f"({type(e).__name__}: {str(e)[:200]}); "
                               f"falling back to {models[i + 1]}")
