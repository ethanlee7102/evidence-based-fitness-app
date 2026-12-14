"""Offline unit tests for the per-IP chat rate limiter (src/utils/ratelimit).

No network, no server - exercises the client-IP extraction and the limits-based
allow/deny. Not marked `eval` -> runs in the CI `not eval` gate.
"""

from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter

from src.utils.ratelimit import client_ip


class _Req:
    """Minimal stand-in for a Starlette Request."""

    def __init__(self, headers=None, client_host=None):
        self.headers = headers or {}
        self.client = type("C", (), {"host": client_host})() if client_host else None


def test_client_ip_is_the_entry_the_trusted_proxy_appended():
    # the proxy appends the address it saw; "6.6.6.6" was sent by the client (forgeable)
    req = _Req(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4"}, client_host="10.0.0.1")
    assert client_ip(req, trusted_hops=1) == "1.2.3.4"


def test_client_ip_with_two_proxies():
    req = _Req(headers={"x-forwarded-for": "6.6.6.6, 1.2.3.4, 10.0.0.2"}, client_host="10.0.0.1")
    assert client_ip(req, trusted_hops=2) == "1.2.3.4"


def test_forged_xff_cannot_pick_the_ip():
    # each request forges a different left entry: the visitor's IP is unchanged
    a = _Req(headers={"x-forwarded-for": "1.1.1.1, 1.2.3.4"})
    b = _Req(headers={"x-forwarded-for": "2.2.2.2, 1.2.3.4"})
    assert client_ip(a, trusted_hops=1) == client_ip(b, trusted_hops=1) == "1.2.3.4"


def test_no_proxy_ignores_the_header():
    req = _Req(headers={"x-forwarded-for": "6.6.6.6"}, client_host="9.9.9.9")
    assert client_ip(req, trusted_hops=0) == "9.9.9.9"


def test_too_few_entries_falls_back_to_peer():
    req = _Req(headers={}, client_host="9.9.9.9")
    assert client_ip(req, trusted_hops=1) == "9.9.9.9"


def test_client_ip_unknown_when_no_peer():
    assert client_ip(_Req(), trusted_hops=1) == "unknown"


def test_limit_allows_then_blocks():
    limiter = MovingWindowRateLimiter(MemoryStorage())
    item = parse("2/minute")
    assert limiter.hit(item, "chat", "ip-a") is True
    assert limiter.hit(item, "chat", "ip-a") is True
    assert limiter.hit(item, "chat", "ip-a") is False  # third over the limit
    # a different IP has its own independent budget
    assert limiter.hit(item, "chat", "ip-b") is True


def test_test_does_not_consume():
    limiter = MovingWindowRateLimiter(MemoryStorage())
    item = parse("1/day")
    assert limiter.test(item, "chat", "ip") is True
    assert limiter.test(item, "chat", "ip") is True  # still available: test() took nothing
    limiter.hit(item, "chat", "ip")
    assert limiter.test(item, "chat", "ip") is False


def test_zero_limit_blocks_immediately():
    limiter = MovingWindowRateLimiter(MemoryStorage())
    assert limiter.hit(parse("0/day"), "chat", "ip") is False
