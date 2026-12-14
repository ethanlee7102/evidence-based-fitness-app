"""Paid-provider failures, sorted into what they mean for a visitor.

Each provider (Anthropic, Gemini, Voyage) raises ProviderError on a non-200 response.
It subclasses RuntimeError and keeps the old message text ("Anthropic API error 529:
..."), so existing callers and the eval judge's retry check are unaffected.

`kind` is what the chat route turns into an honest message:
  - "budget":      out of credit / billing problem / a spend limit was hit. Won't fix
                   itself; the owner has to top up.
  - "account":     the API key is invalid, revoked or lacks access (401/403). Won't fix
                   itself either: the owner has to fix the key.
  - "unavailable": outage, overload, rate limit, timeout. Usually brief.
  - "error":       anything else (a bad request = a bug on our side).
"""

import logging
from typing import Literal

import httpx

logger = logging.getLogger(__name__)

ProviderKind = Literal["budget", "account", "unavailable", "error"]

# Phrases that only appear when the money has run out: Anthropic "Your credit balance is
# too low" / "reached your specified API usage limits"; Google "prepayment credits are
# depleted". Checked on any status, 429 included.
_OUT_OF_MONEY = (
    "credit balance", "credits are depleted", "prepayment", "usage limits",
    "spend limit", "spending limit", "insufficient funds", "insufficient balance",
)
# Broader billing words, trusted only on 400/402/403. A 429 can't use them: Gemini's
# ordinary per-minute rate limit says "check your plan and billing details", and Voyage's
# reduced rate limit without a card says "add a payment method".
_BILLING_WORDS = ("billing", "payment")
_UNAVAILABLE_STATUSES = {408, 409, 425, 429, 500, 502, 503, 504, 529}


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, provider: str, status: int | None, kind: ProviderKind):
        super().__init__(message)
        self.provider = provider
        self.status = status
        self.kind = kind


def classify(status: int | None, body: str) -> ProviderKind:
    text = body.lower()
    if status == 402 or any(w in text for w in _OUT_OF_MONEY):
        return "budget"
    if status in (400, 403) and any(w in text for w in _BILLING_WORDS):
        return "budget"
    if status in (401, 403):
        return "account"
    if status is None or status in _UNAVAILABLE_STATUSES:
        return "unavailable"
    return "error"


def http_error(provider: str, label: str, status: int, body: str) -> ProviderError:
    """The error for a non-200 response: "<label> <status>: <body>"."""
    return ProviderError(f"{label} {status}: {body}", provider=provider, status=status,
                         kind=classify(status, body))


def failure_kind(exc: BaseException) -> ProviderKind:
    """What any exception from the answer pipeline means: a ProviderError carries its
    kind; a network timeout or dropped connection is an outage; the rest is a bug."""
    if isinstance(exc, ProviderError):
        return exc.kind
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return "unavailable"
    return "error"


def alert_if_account_problem(exc: BaseException, where: str) -> None:
    """A provider failure that won't fix itself (out of money, a bad or revoked key)
    gets a CRITICAL log line to alert on, wherever it is caught: the answer writer's
    fallback can hide it from the visitor while the owner still needs to act.

    Once per exception: the writer alerts on the error it then re-raises, and the chat
    route alerts on whatever reaches it, so without the mark one failure would alert
    twice."""
    if getattr(exc, "_alerted", False):
        return
    kind = failure_kind(exc)
    if kind in ("budget", "account"):
        try:
            exc._alerted = True  # type: ignore[attr-defined]
        except AttributeError:  # an exception type that takes no attributes
            pass
        provider = exc.provider if isinstance(exc, ProviderError) else "?"
        label = "BUDGET EXHAUSTED" if kind == "budget" else "API KEY REJECTED"
        logger.critical(f"PROVIDER {label} ({provider}, {where}): {str(exc)[:300]}")
