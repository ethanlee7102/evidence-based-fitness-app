"""Per-IP rate limiting for the public demo, built directly on the `limits` lib.

The check runs in the chat route body (not a decorator) so the owner account can
be exempted from it together with the DB-backed caps, under one guard, using the
already-verified user id.

Best-effort by design: the in-memory store is per-process (resets on cold start,
not shared across App Runner instances). The hard caps are the per-account and
global daily counts in the DB (src/service/chat_usage.py) - not this.
"""

from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter
from starlette.requests import Request

from src.utils.config import config

_storage = MemoryStorage()
_limiter = MovingWindowRateLimiter(_storage)
_chat_limit = parse(config.DEMO_CHAT_RATE)


def client_ip(request: Request, trusted_hops: int | None = None) -> str:
    """The visitor's IP. Each proxy APPENDS the address it received the request from
    to X-Forwarded-For, so with N trusted proxies the client is the Nth entry from
    the right; entries further left came from the client itself and are forgeable.
    With fewer entries than hops the request didn't come through the proxy chain:
    fall back to the socket peer."""
    hops = config.TRUSTED_PROXY_HOPS if trusted_hops is None else trusted_hops
    peer = request.client.host if request.client else "unknown"
    if hops <= 0:
        return peer
    hops_seen = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",")]
    hops_seen = [h for h in hops_seen if h]
    if len(hops_seen) < hops:
        return peer
    return hops_seen[-hops]


def chat_rate_ok(request: Request) -> bool:
    """Whether the caller's IP still has chat budget. Consumes nothing: a request the
    account cap or global ceiling then refuses must not use up a shared IP's budget
    (an office or household), so the unit is taken by record_chat once it is charged."""
    return _limiter.test(_chat_limit, "chat", client_ip(request))


def record_chat(request: Request) -> None:
    """Take one unit of the caller IP's chat budget (after the chat was charged)."""
    _limiter.hit(_chat_limit, "chat", client_ip(request))
