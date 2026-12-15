"""What a visitor sees when something goes wrong: honest, plain text that doesn't
look like a bug, in one shape everywhere: {code, detail, retryable}.

- `detail` is final visitor-facing text (the client shows it as is). Internal error
  messages never reach it; they go to the logs.
- `retryable` says whether trying again can help (a Retry button makes no sense for a
  daily limit or an exhausted budget).

Used by the chat route (429s and the SSE `error` event) and by the app-wide handlers
below (any unhandled exception, invalid request bodies).
"""

import logging
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from limits import parse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.provider_errors import failure_kind
from src.utils.config import config

logger = logging.getLogger(__name__)


def _rate_window(rate: str) -> str:
    """The per-IP limit's moving window in words: '40/day' -> 'past 24 hours'."""
    item = parse(rate)
    seconds = item.get_expiry()
    if seconds % 3600 == 0:
        n, unit = seconds // 3600, "hour"
    elif seconds % 60 == 0:
        n, unit = seconds // 60, "minute"
    else:
        n, unit = seconds, "second"
    return f"past {unit}" if n == 1 else f"past {n} {unit}s"

# code -> (detail, retryable)
CHAT_ERRORS: dict[str, tuple[str, bool]] = {
    "user_limit": (
        f"You've used today's {config.DEMO_USER_DAILY_CHAT_LIMIT} demo questions. "
        "They reset at midnight UTC.", False),
    "global_limit": (
        "The demo has reached its daily question limit (it keeps the demo free to run). "
        "It resets at midnight UTC.", False),
    "ip_limit": (
        "This network has reached the demo's question limit for the "
        f"{_rate_window(config.DEMO_CHAT_RATE)}. Please try again later.", False),
    "budget_exhausted": (
        "The research assistant is paused: this demo runs on a small budget, and it's "
        "used up for now. Your workouts and history still work.", False),
    "answer_in_progress": (
        "Your previous question in this chat is still being answered. Ask this one "
        "once that answer has arrived.", True),
    "unavailable": (
        "The research assistant can't reach its AI service right now. This is usually "
        "brief, so please try again in a few minutes.", True),
    "internal": (
        "Something went wrong on our side while answering. Please try again.", True),
    "interrupted": (
        "The answer was cut off because the AI service stopped responding. "
        "Please try again.", True),
}

# App-wide (any endpoint): not chat-specific wording.
_APP_UNAVAILABLE = (
    "The service is temporarily unavailable. Please try again in a few minutes.")
_APP_INTERNAL = "Something went wrong on our side. Please try again."


def error_body(code: str, **extra) -> dict:
    detail, retryable = CHAT_ERRORS[code]
    return {"code": code, "detail": detail, "retryable": retryable, **extra}


def chat_failure_code(exc: BaseException, answered: bool) -> str:
    """The code for an answer that failed: an exhausted budget is said plainly even
    mid-answer (it won't fix itself); otherwise a cut-off answer is `interrupted`."""
    kind = failure_kind(exc)
    if kind == "budget":
        return "budget_exhausted"
    if answered:
        return "interrupted"
    return "unavailable" if kind == "unavailable" else "internal"


# PostgREST codes for "can't reach / connect to the database"; Postgres SQLSTATE classes
# 08 (connection), 53 (insufficient resources), 57 (operator intervention, e.g. 57014
# statement timeout, 57P01 shutdown).
_DB_DOWN_CODES = {"PGRST000", "PGRST001", "PGRST002", "PGRST003"}
_DB_DOWN_SQLSTATE_CLASSES = ("08", "53", "57")


def _looks_like_outage(exc: BaseException) -> bool:
    """A dependency we call (Supabase, a provider) is down or unreachable."""
    if failure_kind(exc) == "unavailable":
        return True
    # postgrest's APIError.code is the Postgres SQLSTATE or a PGRST code (e.g. "42501" =
    # permission denied, a bug, not an outage); only for a non-JSON reply is it the HTTP
    # status, as an int.
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code >= 500
    if isinstance(code, str):
        return code in _DB_DOWN_CODES or (
            len(code) == 5 and code.startswith(_DB_DOWN_SQLSTATE_CLASSES))
    return False


def _too_long_message(exc: RequestValidationError) -> Optional[str]:
    for err in exc.errors():
        if err.get("type") == "string_too_long":
            limit = (err.get("ctx") or {}).get("max_length")
            if limit:
                return f"That's too long: please keep it under {limit:,} characters."
    return None


def _unhandled_response(request: Request, exc: Exception) -> JSONResponse:
    outage = _looks_like_outage(exc)
    logger.error(f"Unhandled {type(exc).__name__} on {request.method} {request.url.path}: "
                 f"{str(exc)[:500]}", exc_info=not outage)
    if outage:
        return JSONResponse(status_code=503, content={
            "code": "unavailable", "detail": _APP_UNAVAILABLE, "retryable": True})
    return JSONResponse(status_code=500, content={
        "code": "internal", "detail": _APP_INTERNAL, "retryable": True})


class CatchUnhandledErrors:
    """Turns a crash into the JSON error shape instead of a bare "Internal Server Error".

    A plain ASGI middleware rather than `@app.exception_handler(Exception)`: that handler
    runs outside CORSMiddleware, so its response would lack CORS headers and the browser
    would hide it (the client would report a connection failure instead). Add this
    BEFORE CORSMiddleware so it sits inside it. HTTPExceptions (401, 404) never reach it:
    FastAPI's own handlers answer those further in. A failure after a response has
    started (mid-stream) can't be replaced; the chat stream handles its own errors.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_tracking(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_tracking)
        except Exception as exc:
            if started:
                raise
            await _unhandled_response(Request(scope), exc)(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    """Call before adding CORSMiddleware (see CatchUnhandledErrors)."""

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI's default puts a list of objects in `detail`, which the client would
        # show as "[object Object]". Keep the list under `errors` for debugging.
        detail = _too_long_message(exc) or "That request wasn't valid. Please check it and try again."
        return JSONResponse(status_code=422, content={
            "code": "invalid_request", "detail": detail, "retryable": False,
            "errors": jsonable_encoder(exc.errors()),
        })

    app.add_middleware(CatchUnhandledErrors)
