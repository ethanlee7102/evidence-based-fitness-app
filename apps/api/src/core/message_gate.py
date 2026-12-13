"""Message gate: does this chat message need a research answer at all?

Small talk ("thanks!", "hi", "what can you do?") and off-topic requests ("what's the
capital of France?") used to go through the whole pipeline: a follow-up rewrite that
turned "thanks!" into another research question, retrieval, and a ~25 s cited answer
(or an awkward "the sources mention Paris incidentally" refusal). A fast model now
classifies each message first and writes the short reply for the two non-research kinds.

Bias: when unsure, research. A false "research" costs one normal answer; a false skip
withholds an answer from a real question. Any failure (no key, timeout, API error,
malformed output) also means research, so the gate can only ever skip work, never block
an answer. The chat runs it concurrently with retrieval (see rag_query_stream), so it
adds no wait to research questions.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Literal

from src.core import anthropic_provider
from src.core.bottom_line import split_bottom_line
from src.utils.config import config

logger = logging.getLogger(__name__)

Route = Literal["research", "small_talk", "off_topic"]

GATE_SYSTEM = """\
You sort messages sent to Flame Fitness, a chat assistant that answers questions about \
exercise, training, nutrition, supplements, sleep and recovery from a library of research \
papers, with citations.

Decide the route for the LATEST user message, reading it in the context of the conversation:
- "research": any question or request about training, exercise, sports, nutrition, diet, \
supplements, body composition, sleep, recovery, injuries, pain, health or medication in \
relation to exercise, or the user's own training or body. This includes follow-ups that \
only make sense with the conversation ("why?", "what about arms?", "and for women?", \
"how much is that per day?"), requests for programs or plans, and messages that combine \
small talk with a question ("thanks! and what about protein?").
- "small_talk": greetings, thanks, acknowledgements, compliments, goodbyes, or questions \
about the assistant itself ("who are you?", "what can you do?"), with no question to research.
- "off_topic": a request clearly unrelated to fitness, nutrition or health (geography, \
coding, maths, news, entertainment, other trivia).
If you are not sure, choose "research".

For "research", set reply to "". For the other two, write the reply the user will see: \
one or two short, friendly sentences in the user's language. For small talk, respond \
naturally (to "what can you do?": you answer training, nutrition and recovery questions \
from research papers, with citations). For off topic, say briefly that you only cover \
exercise science, nutrition and recovery, and do not answer the off-topic request itself. \
Never give fitness or health advice in a reply: that needs the research route.\
"""

GATE_SCHEMA = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": ["research", "small_talk", "off_topic"]},
        "reply": {"type": "string"},
    },
    "required": ["route", "reply"],
    "additionalProperties": False,
}

_MAX_TOKENS = 300
# Earlier turns shown to the gate: enough to read "why?" or "thanks" in context.
_CONTEXT_MESSAGES = 4
_CONTEXT_CHARS = 600


@dataclass
class GateDecision:
    route: Route
    reply: str | None  # the reply to send instead of a research answer; None for research
    time_ms: float

    @property
    def needs_research(self) -> bool:
        return self.route == "research"


def _research(start: float) -> GateDecision:
    return GateDecision("research", None, (time.perf_counter() - start) * 1000)


def _context(history: list[dict] | None) -> str:
    """The last few turns, answers shortened to their bottom line (or first characters)."""
    lines = []
    for msg in (history or [])[-_CONTEXT_MESSAGES:]:
        content = msg["content"]
        if msg["role"] == "assistant":
            content = split_bottom_line(content).bottom_line or content
        content = content.strip()
        if len(content) > _CONTEXT_CHARS:
            content = content[:_CONTEXT_CHARS] + "…"
        lines.append(f"{'User' if msg['role'] == 'user' else 'Assistant'}: {content}")
    return "\n".join(lines)


def build_prompt(message: str, history: list[dict] | None) -> str:
    context = _context(history)
    if context:
        return f"Conversation so far:\n{context}\n\nLatest user message:\n{message}"
    return f"Latest user message (first in the conversation):\n{message}"


async def gate_message(message: str, history: list[dict] | None = None) -> GateDecision:
    """Classify `message`; never raises (any failure routes to research)."""
    start = time.perf_counter()
    if not config.MESSAGE_GATE_ENABLED:
        return _research(start)
    if not config.ANTHROPIC_API_KEY:
        logger.warning("Message gate skipped: ANTHROPIC_API_KEY not configured")
        return _research(start)
    try:
        out = await asyncio.wait_for(
            anthropic_provider.generate_structured(
                prompt=build_prompt(message, history),
                schema=GATE_SCHEMA,
                system=GATE_SYSTEM,
                max_tokens=_MAX_TOKENS,
                model=config.MESSAGE_GATE_MODEL,
            ),
            timeout=config.MESSAGE_GATE_TIMEOUT_S,
        )
        route = out["route"]
        reply = str(out.get("reply") or "").strip()
    except Exception as e:  # timeout, HTTP/API error, malformed output: research
        logger.warning(f"Message gate failed after {(time.perf_counter() - start) * 1000:.0f}ms "
                       f"({type(e).__name__}: {e}); treating as research")
        return _research(start)
    elapsed = (time.perf_counter() - start) * 1000
    if route not in ("small_talk", "off_topic"):
        return GateDecision("research", None, elapsed)
    if not reply:  # nothing to send instead: answer normally
        logger.warning(f"Message gate routed to {route} without a reply; treating as research")
        return GateDecision("research", None, elapsed)
    logger.info(f"Message gate ({elapsed:.0f}ms): {route} for \"{message[:60]}\"")
    return GateDecision(route, reply, elapsed)
