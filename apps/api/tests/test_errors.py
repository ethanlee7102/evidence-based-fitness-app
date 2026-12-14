"""Offline tests for the app-wide error handling (src/api/errors.py) and the provider
failure classes (src/core/provider_errors.py): a visitor gets the {code, detail,
retryable} shape, with CORS headers, instead of a bare 500 or a pydantic error list."""

import httpx
import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from src.api.errors import chat_failure_code, register_error_handlers
from src.core.provider_errors import (
    ProviderError,
    alert_if_account_problem,
    classify,
    failure_kind,
    http_error,
)

ORIGIN = "http://localhost:5173"


class _Body(BaseModel):
    message: str = Field(..., max_length=5)


class _PostgrestLikeError(Exception):
    def __init__(self, code):
        super().__init__("upstream")
        self.code = code


def _app() -> TestClient:
    app = FastAPI()
    register_error_handlers(app)  # before CORS, as in app.py
    app.add_middleware(CORSMiddleware, allow_origins=[ORIGIN], allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.get("/bug")
    async def bug():
        raise ValueError("internal detail that must not leak")

    @app.get("/db-down")
    async def db_down():
        raise _PostgrestLikeError(503)  # non-JSON reply: the HTTP status, as an int

    @app.get("/db-timeout")
    async def db_timeout():
        raise _PostgrestLikeError("57014")  # SQLSTATE: statement timeout

    @app.get("/pgrst-down")
    async def pgrst_down():
        raise _PostgrestLikeError("PGRST001")  # PostgREST can't connect to the DB

    @app.get("/rls-denied")
    async def rls_denied():
        raise _PostgrestLikeError("42501")  # SQLSTATE: permission denied = a bug

    @app.get("/timeout")
    async def timeout():
        raise httpx.ReadTimeout("slow")

    @app.post("/echo")
    async def echo(body: _Body):
        return body

    return TestClient(app, raise_server_exceptions=False)


def test_crash_is_a_json_500_with_cors_headers():
    resp = _app().get("/bug", headers={"Origin": ORIGIN})
    assert resp.status_code == 500
    assert resp.json() == {"code": "internal", "retryable": True,
                           "detail": "Something went wrong on our side. Please try again."}
    # without this header the browser hides the body and the client says "can't connect"
    assert resp.headers["access-control-allow-origin"] == ORIGIN


@pytest.mark.parametrize("path", ["/db-down", "/db-timeout", "/pgrst-down", "/timeout"])
def test_outage_is_a_503(path):
    resp = _app().get(path, headers={"Origin": ORIGIN})
    assert resp.status_code == 503
    assert resp.json()["code"] == "unavailable"


def test_a_db_error_that_is_a_bug_is_not_an_outage():
    # "42501" is all digits and >= 500 as a number, but it's a SQLSTATE, not a status
    resp = _app().get("/rls-denied")
    assert resp.status_code == 500 and resp.json()["code"] == "internal"


def test_too_long_is_a_plain_sentence():
    body = _app().post("/echo", json={"message": "123456"}).json()
    assert body["code"] == "invalid_request" and body["retryable"] is False
    assert body["detail"] == "That's too long: please keep it under 5 characters."
    assert isinstance(body["errors"], list)


def test_http_exceptions_keep_their_own_handler():
    assert _app().get("/nope").json() == {"detail": "Not Found"}


@pytest.mark.parametrize("status, body, kind", [
    (400, '{"error":{"message":"Your credit balance is too low to access the Anthropic API."}}', "budget"),
    (402, "payment required", "budget"),
    (403, "Billing has not been enabled for this project", "budget"),
    (429, "You have reached your specified API usage limits", "budget"),
    # Gemini's ordinary per-minute rate limit mentions billing: still just a rate limit
    (429, '{"error":{"code":429,"message":"You exceeded your current quota, please check '
          'your plan and billing details.","status":"RESOURCE_EXHAUSTED"}}', "unavailable"),
    # Voyage's reduced rate limit without a card
    (429, "You have not yet added your payment method in the billing page", "unavailable"),
    (429, "Your prepayment credits are depleted.", "budget"),
    (403, "Billing account is disabled", "budget"),
    (403, "Permission denied on resource project", "account"),
    (529, "overloaded", "unavailable"),
    (503, "unavailable", "unavailable"),
    (400, "invalid model", "error"),
    (401, "invalid x-api-key", "account"),
])
def test_classify(status, body, kind):
    assert classify(status, body) == kind


def test_http_error_keeps_the_old_message_text():
    # the eval judge's retry check reads "<Provider> API error <status>" from the message
    e = http_error("anthropic", "Anthropic API error", 529, "overloaded")
    assert isinstance(e, RuntimeError) and str(e) == "Anthropic API error 529: overloaded"


def test_failure_kind_and_codes():
    budget = ProviderError("x", provider="voyage", status=402, kind="budget")
    assert failure_kind(httpx.ConnectError("down")) == "unavailable"
    assert failure_kind(ValueError("x")) == "error"
    assert chat_failure_code(budget, answered=True) == "budget_exhausted"
    assert chat_failure_code(httpx.ConnectError("down"), answered=False) == "unavailable"
    assert chat_failure_code(httpx.ConnectError("down"), answered=True) == "interrupted"
    assert chat_failure_code(ValueError("x"), answered=False) == "internal"
    bad_key = ProviderError("x", provider="anthropic", status=401, kind="account")
    assert chat_failure_code(bad_key, answered=False) == "internal"  # "on our side": true


def test_limit_message_uses_the_configured_limit():
    from src.api.errors import CHAT_ERRORS
    from src.utils.config import config
    assert f"today's {config.DEMO_USER_DAILY_CHAT_LIMIT} demo questions" in CHAT_ERRORS["user_limit"][0]


@pytest.mark.parametrize("rate, words", [
    ("40/day", "past 24 hours"), ("10/hour", "past hour"), ("5/minute", "past minute"),
    ("100/2 hours", "past 2 hours"), ("3/30 seconds", "past 30 seconds"),
])
def test_ip_limit_names_the_configured_window(rate, words):
    from src.api.errors import _rate_window
    assert _rate_window(rate) == words


def test_one_failure_alerts_once(caplog):
    # The writer alerts on the error it re-raises, then the chat route sees it again.
    e = ProviderError("Anthropic API error 400: credit balance is too low",
                      provider="anthropic", status=400, kind="budget")
    with caplog.at_level("CRITICAL"):
        alert_if_account_problem(e, "writer claude-sonnet-5-5")
        alert_if_account_problem(e, "chat session s1")
    critical = [r for r in caplog.records if r.levelname == "CRITICAL"]
    assert len(critical) == 1 and "writer claude-sonnet-5-5" in critical[0].message
