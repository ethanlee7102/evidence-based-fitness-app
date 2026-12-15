"""Offline tests for the /chat/message SSE stream: event order (progress first, then
sources, then text) and a retrieval failure surfacing as an `error` event, not a 500.
No network: the session store, RAG pipeline, trace logger and rate limits are stubbed.
"""

import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import src.api.chat as chat_api
from src.schema.rag import ChunkResponse, StreamingRAGResult
from src.utils.auth import get_current_token, get_current_user
from src.utils.config import config


class _FakeChatService:
    saved: list[tuple] = []

    def __init__(self, token):
        pass

    def create_session(self, user_id):
        return {"id": "S1"}

    def get_session(self, session_id, user_id):
        return {"id": session_id}

    def get_recent_messages(self, *a, **kw):
        return []

    def save_message(self, session_id, role, content, citations=None):
        self.saved.append((role, content))
        return {"id": f"M-{role}"}

    def update_session_timestamp(self, session_id):
        pass

    def update_session_title(self, *a):
        pass


def _chunk(i: int) -> ChunkResponse:
    return ChunkResponse(chunk_id=f"c{i}", paper_id=f"p{i}", chunk_text="t", chunk_index=0,
                         similarity=0.5, title=f"Paper {i}", authors="A", year=2020,
                         category="hypertrophy")


def _rag_result(chunks, pieces=("Hello ", "world.")):
    async def stream():
        for p in pieces:
            yield p

    return StreamingRAGResult(
        chunks=chunks, query="q", rewritten_query=None, prompt_sent="", retrieval_time_ms=1.0,
        embedding_time_ms=1.0, rerank_time_ms=1.0, model="m", grounded=bool(chunks), stream=stream(),
    )


@pytest.fixture
def client(monkeypatch):
    _FakeChatService.saved = []
    traces: list[dict] = []
    monkeypatch.setattr(chat_api, "ChatService", _FakeChatService)
    monkeypatch.setattr(chat_api, "log_trace", lambda **kw: traces.append(kw))
    monkeypatch.setattr(config, "OWNER_USER_ID", "owner")  # skip rate limits / daily ceiling

    titled: list[str] = []

    async def no_title(query, *a, **kw):
        titled.append(query)

    monkeypatch.setattr(chat_api, "_generate_title", no_title)
    app = FastAPI()
    app.include_router(chat_api.router)
    app.dependency_overrides[get_current_user] = lambda: "owner"
    app.dependency_overrides[get_current_token] = lambda: "tok"
    c = TestClient(app)
    c.traces = traces
    c.titled = titled
    return c


def _events(resp) -> list[tuple[str, dict]]:
    out = []
    for block in resp.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_progress_then_sources_then_text(client, monkeypatch):
    async def fake_rag(**kw):
        return _rag_result([_chunk(1), _chunk(2)])

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    resp = client.post("/chat/message", json={"message": "how many sets?"})
    assert resp.status_code == 200
    events = _events(resp)
    names = [e for e, _ in events]
    # a short answer is held until the splitter rules out a "Bottom line:" label
    assert names == ["session", "status", "citations", "status", "data", "done"]
    assert events[4][1] == {"text": "Hello world."}
    assert events[1][1] == {"stage": "searching"}
    assert events[3][1] == {"stage": "writing", "sources": 2}
    assert [c["chunk_id"] for c in events[2][1]["chunks"]] == ["c1", "c2"]
    assert ("assistant", "Hello world.") in _FakeChatService.saved
    assert client.traces and client.traces[0].get("error") is None
    assert client.traces[0]["route"] == "research"


def test_retrieval_failure_is_an_error_event_not_a_500(client, monkeypatch):
    async def broken_rag(**kw):
        raise RuntimeError("voyage down")

    monkeypatch.setattr(chat_api, "rag_query_stream", broken_rag)
    resp = client.post("/chat/message", json={"message": "how many sets?"})
    assert resp.status_code == 200  # the stream had already started
    names = [e for e, _ in _events(resp)]
    assert names == ["session", "status", "error"]
    assert not any(role == "assistant" for role, _ in _FakeChatService.saved)
    assert client.traces[0]["error"].startswith("RuntimeError")
    assert client.traces[0]["chunks"] == []


def test_bottom_line_is_sent_as_its_own_event_and_the_full_answer_is_saved(client, monkeypatch):
    pieces = ["**Bottom line:** Eat enough ", "protein [A, 2020].", "\n\n## Det", "ails\n\nMore text."]

    async def fake_rag(**kw):
        return _rag_result([_chunk(1)], pieces)

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    events = _events(client.post("/chat/message", json={"message": "protein?"}))
    text_events = [(e, d["text"]) for e, d in events if e in ("bottom_line", "data")]
    assert text_events[0] == ("bottom_line", "Eat enough protein [A, 2020].")
    assert "".join(t for e, t in text_events if e == "data") == "## Details\n\nMore text."
    assert ("assistant", "".join(pieces)) in _FakeChatService.saved


def test_messages_api_splits_saved_answers():
    from src.schema.rag import MessageResponse

    base = {"id": "m", "session_id": "s", "created_at": "2026-12-12T00:00:00Z"}
    a = MessageResponse(**base, role="assistant", content="**Bottom line:** Short.\n\nLong details.")
    assert (a.bottom_line, a.details) == ("Short.", "Long details.")
    old = MessageResponse(**base, role="assistant", content="An older answer without a label.")
    assert old.bottom_line is None and old.details is None
    user = MessageResponse(**base, role="user", content="**Bottom line:** typed by a user\n\nx")
    assert user.bottom_line is None


def test_text_held_by_the_splitter_is_shown_before_an_error(client, monkeypatch):
    async def failing_stream():
        yield "**Bottom line:** Half a summ"
        raise RuntimeError("writer died")

    async def fake_rag(**kw):
        r = _rag_result([_chunk(1)])
        r.stream = failing_stream()
        return r

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    events = _events(client.post("/chat/message", json={"message": "q"}))
    names = [e for e, _ in events]
    assert names[-2:] == ["data", "error"]
    assert events[-2][1] == {"text": "**Bottom line:** Half a summ"}
    assert not any(role == "assistant" for role, _ in _FakeChatService.saved)



def test_gated_reply_has_no_sources_and_is_saved(client, monkeypatch):
    async def fake_rag(**kw):
        r = _rag_result([], pieces=("You're welcome!",))
        r.route = "small_talk"
        return r

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    events = _events(client.post("/chat/message", json={"message": "thanks!"}))
    # no citations event: the client keeps grounded=true, so no "no research found" note
    assert [e for e, _ in events] == ["session", "status", "data", "done"]
    assert events[2][1] == {"text": "You're welcome!"}
    assert ("assistant", "You're welcome!") in _FakeChatService.saved
    trace = client.traces[0]
    assert (trace["route"], trace["grounded"]) == ("small_talk", None)  # not "ungrounded"


def test_title_comes_from_the_first_research_answer_not_small_talk(client, monkeypatch):
    route = {"r": "small_talk"}

    async def fake_rag(**kw):
        r = _rag_result([], pieces=("Hi there!",)) if route["r"] == "small_talk" \
            else _rag_result([_chunk(1)])
        r.route = route["r"]
        return r

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    client.post("/chat/message", json={"message": "hi"})
    assert client.titled == []  # a chat that opens with "hi" is not named after it
    route["r"] = "research"
    # an existing session with no title yet (get_session returns no title)
    client.post("/chat/message", json={"message": "how many sets?", "session_id": "S1"})
    assert client.titled == ["how many sets?"]


def test_titled_session_is_not_retitled(client, monkeypatch):
    async def fake_rag(**kw):
        return _rag_result([_chunk(1)])

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    monkeypatch.setattr(_FakeChatService, "get_session",
                        lambda self, sid, uid: {"id": sid, "title": "Sets"})
    client.post("/chat/message", json={"message": "and for arms?", "session_id": "S1"})
    assert client.titled == []


# --- Demo limits (non-owner caller) ---

from src.service.chat_usage import ChargeResult, ChatUsage  # noqa: E402


def _as_guest(client, monkeypatch, charge: ChargeResult, ip_ok: bool = True):
    """Switch the client to a non-owner caller with stubbed IP and DB limits."""
    client.app.dependency_overrides[get_current_user] = lambda: "guest"
    monkeypatch.setattr(chat_api, "chat_rate_ok", lambda request: ip_ok)
    recorded: list[str] = []
    monkeypatch.setattr(chat_api, "record_chat", lambda request: recorded.append("ip"))
    client.recorded = recorded
    charged: list[str] = []

    def fake_charge(user_id):
        charged.append(user_id)
        return charge

    monkeypatch.setattr(chat_api, "charge_chat", fake_charge)

    async def fake_rag(**kw):
        return _rag_result([_chunk(1)])

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    created: list[str] = []
    monkeypatch.setattr(_FakeChatService, "create_session",
                        lambda self, uid: created.append(uid) or {"id": "S1"})
    return charged, created


def test_guest_done_event_reports_remaining_questions(client, monkeypatch):
    usage = ChatUsage(used=3, limit=10, remaining=7)
    charged, _ = _as_guest(client, monkeypatch, ChargeResult(True, None, usage))
    events = _events(client.post("/chat/message", json={"message": "how many sets?"}))
    assert charged == ["guest"]
    done = events[-1]
    assert done[0] == "done"
    assert done[1]["usage"] == {"used": 3, "limit": 10, "remaining": 7, "resets_at": None}


def test_owner_is_never_limited_and_done_event_has_no_usage(client, monkeypatch):
    async def fake_rag(**kw):
        return _rag_result([_chunk(1)])

    calls: list[str] = []
    monkeypatch.setattr(chat_api, "chat_rate_ok", lambda r: calls.append("ip") or True)
    monkeypatch.setattr(chat_api, "record_chat", lambda r: calls.append("record"))
    monkeypatch.setattr(chat_api, "charge_chat", lambda uid: calls.append("charge"))
    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    events = _events(client.post("/chat/message", json={"message": "how many sets?"}))
    assert events[-1] == ("done", {"message_id": "M-assistant", "usage": None})
    assert calls == []  # the owner skips every limit


@pytest.mark.parametrize("reason", ["user_limit", "global_limit"])
def test_limit_reached_is_a_coded_429_and_creates_no_session(client, monkeypatch, reason):
    usage = ChatUsage(used=10, limit=10, remaining=0)
    _, created = _as_guest(client, monkeypatch, ChargeResult(False, reason, usage))
    resp = client.post("/chat/message", json={"message": "how many sets?"})
    assert resp.status_code == 429
    body = resp.json()
    assert body["code"] == reason
    assert isinstance(body["detail"], str) and body["detail"]  # what the client shows today
    assert body["usage"]["remaining"] == 0
    assert created == []  # no empty "New Chat" left behind
    assert _FakeChatService.saved == []
    assert client.recorded == []  # a refused message doesn't use up the IP's budget


def test_ip_limit_is_checked_before_the_db_count(client, monkeypatch):
    charged, created = _as_guest(
        client, monkeypatch, ChargeResult(True, None, ChatUsage(1, 10, 9)), ip_ok=False)
    resp = client.post("/chat/message", json={"message": "how many sets?"})
    assert resp.status_code == 429
    assert resp.json()["code"] == "ip_limit"
    assert charged == [] and created == [] and client.recorded == []


def test_charged_message_takes_an_ip_unit(client, monkeypatch):
    _as_guest(client, monkeypatch, ChargeResult(True, None, ChatUsage(1, 10, 9)))
    client.post("/chat/message", json={"message": "how many sets?"})
    assert client.recorded == ["ip"]


def test_bad_session_is_404_before_any_limit_is_counted(client, monkeypatch):
    charged, _ = _as_guest(
        client, monkeypatch, ChargeResult(True, None, ChatUsage(1, 10, 9)))
    monkeypatch.setattr(_FakeChatService, "get_session", lambda self, sid, uid: None)
    resp = client.post("/chat/message", json={"message": "hi", "session_id": "nope"})
    assert resp.status_code == 404
    assert charged == []


def test_usage_endpoint(client, monkeypatch):
    assert client.get("/chat/usage").json()["limit"] is None  # owner: unlimited
    client.app.dependency_overrides[get_current_user] = lambda: "guest"
    monkeypatch.setattr(chat_api, "get_chat_usage",
                        lambda uid: ChatUsage(used=4, limit=10, remaining=6))
    assert client.get("/chat/usage").json() == {
        "used": 4, "limit": 10, "remaining": 6, "resets_at": None}


# --- Honest errors: what a visitor sees when an answer fails ---

from src.core.provider_errors import ProviderError  # noqa: E402


def _failing_rag(monkeypatch, exc, after_text=None):
    async def stream():
        if after_text:
            yield after_text
        raise exc

    async def fake_rag(**kw):
        if after_text is None:
            raise exc
        r = _rag_result([_chunk(1)])
        r.stream = stream()
        return r

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)


def _guest_with_refunds(client, monkeypatch):
    _as_guest(client, monkeypatch, ChargeResult(True, None, ChatUsage(1, 10, 9)))
    refunds: list[str] = []
    monkeypatch.setattr(chat_api, "refund_chat", lambda uid: refunds.append(uid))
    return refunds


@pytest.mark.parametrize("exc, after_text, code, retryable", [
    (ProviderError("Voyage API error 402: payment required", provider="voyage",
                   status=402, kind="budget"), None, "budget_exhausted", False),
    (ProviderError("Anthropic API error 529: overloaded", provider="anthropic",
                   status=529, kind="unavailable"), None, "unavailable", True),
    (RuntimeError("a bug"), None, "internal", True),
    (ProviderError("Anthropic stream error: overloaded_error", provider="anthropic",
                   status=None, kind="unavailable"), "Half an ans", "interrupted", True),
    (ProviderError("Anthropic stream error: billing_error", provider="anthropic",
                   status=None, kind="budget"), "Half an ans", "budget_exhausted", False),
])
def test_failed_answer_is_an_honest_error_and_refunded(client, monkeypatch, exc, after_text,
                                                       code, retryable):
    refunds = _guest_with_refunds(client, monkeypatch)
    _failing_rag(monkeypatch, exc, after_text)
    events = _events(client.post("/chat/message", json={"message": "how many sets?"}))
    name, data = events[-1]
    assert name == "error"
    assert (data["code"], data["retryable"]) == (code, retryable)
    assert data["detail"] and "Error" not in data["detail"]  # visitor text, not internals
    assert refunds == ["guest"]  # a failed answer doesn't use up a question


def test_budget_failure_alerts_the_owner(client, monkeypatch, caplog):
    _guest_with_refunds(client, monkeypatch)
    _failing_rag(monkeypatch, ProviderError("Voyage API error 402: x", provider="voyage",
                                            status=402, kind="budget"))
    with caplog.at_level("CRITICAL"):
        client.post("/chat/message", json={"message": "q"})
    assert any("PROVIDER BUDGET EXHAUSTED (voyage" in r.message for r in caplog.records)


def test_owner_failure_is_not_refunded(client, monkeypatch):
    refunds: list[str] = []
    monkeypatch.setattr(chat_api, "refund_chat", lambda uid: refunds.append(uid))
    _failing_rag(monkeypatch, RuntimeError("x"))
    events = _events(client.post("/chat/message", json={"message": "q"}))
    assert events[-1][1]["code"] == "internal"
    assert refunds == []  # the owner was never charged


def test_db_failure_before_the_stream_is_refunded(client, monkeypatch):
    refunds = _guest_with_refunds(client, monkeypatch)

    def broken_save(self, *a, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(_FakeChatService, "save_message", broken_save)
    with pytest.raises(RuntimeError):  # the app-wide handler answers it (tested below)
        client.post("/chat/message", json={"message": "q"})
    assert refunds == ["guest"]


def test_answer_save_failure_is_an_error_not_a_hang(client, monkeypatch):
    async def fake_rag(**kw):
        return _rag_result([_chunk(1)])

    def save(self, session_id, role, content, citations=None):
        if role == "assistant":
            raise RuntimeError("db down")
        return {"id": "M-user"}

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    monkeypatch.setattr(_FakeChatService, "save_message", save)
    events = _events(client.post("/chat/message", json={"message": "q"}))
    assert events[-1][0] == "error" and events[-1][1]["code"] == "internal"
    assert "done" not in [e for e, _ in events]


def test_limit_429_has_the_error_shape(client, monkeypatch):
    _as_guest(client, monkeypatch, ChargeResult(False, "user_limit", ChatUsage(10, 10, 0)))
    body = client.post("/chat/message", json={"message": "q"}).json()
    assert (body["code"], body["retryable"]) == ("user_limit", False)
    assert "10 demo questions" in body["detail"]


def test_answer_finishes_after_the_client_disconnects():
    """A visitor who opens another chat mid-answer disconnects; the answer must still be
    written to the end (and so saved): the question was already saved and charged."""

    async def scenario():
        finished = asyncio.Event()
        release = asyncio.Event()

        async def events():
            yield "first"
            await release.wait()
            yield "second"
            finished.set()  # stands in for saving the answer, after the last event

        relay = chat_api._detached(events(), "test")
        received = []

        async def client():
            async for event in relay:
                received.append(event)

        listener = asyncio.create_task(client())

        async def first_event():
            while not received:
                await asyncio.sleep(0)

        await asyncio.wait_for(first_event(), timeout=1)
        listener.cancel()  # how Starlette ends a response whose client went away
        await asyncio.gather(listener, return_exceptions=True)

        release.set()
        await asyncio.wait_for(finished.wait(), timeout=1)
        assert received == ["first"]

    asyncio.run(scenario())


def test_detached_stream_relays_every_event_in_order():
    async def scenario():
        async def events():
            for e in ("a", "b", "c"):
                yield e

        return [e async for e in chat_api._detached(events(), "test")]

    assert asyncio.run(scenario()) == ["a", "b", "c"]


def test_a_crash_outside_the_stream_handling_ends_with_an_error_event():
    """Not a bare close: the app would read that as a dropped connection and wait for an
    answer that isn't coming."""

    async def scenario():
        async def events():
            yield "first"
            raise RuntimeError("bug")

        relay = chat_api._detached(events(), "test")
        return await asyncio.wait_for(_collect(relay), timeout=1)

    got = asyncio.run(scenario())
    assert got[0] == "first"
    assert got[1].startswith("event: error") and '"internal"' in got[1]
    assert len(got) == 2


async def _collect(relay):
    return [e async for e in relay]


def test_cancelled_answer_is_refunded_and_releases_the_session():
    """A server shutdown cancels the answer itself: nothing was saved, so the unit is
    given back, and the session isn't left marked as being answered."""

    async def scenario():
        calls = []
        started = asyncio.Event()

        async def events():
            started.set()
            await asyncio.Event().wait()  # never finishes on its own
            yield "never"

        chat_api._detached(
            events(), "test",
            on_cancel=lambda: calls.append("refund"),
            on_finish=lambda: calls.append("finish"),
        )
        await asyncio.wait_for(started.wait(), timeout=1)
        tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        return calls

    assert asyncio.run(scenario()) == ["refund", "finish"]


def test_second_question_while_an_answer_is_being_written_is_a_409(client, monkeypatch):
    monkeypatch.setattr(chat_api, "_answering", {"S9"})
    resp = client.post("/chat/message", json={"message": "next?", "session_id": "S9"})
    assert resp.status_code == 409
    assert resp.json()["code"] == "answer_in_progress"
    assert _FakeChatService.saved == []


def test_session_is_released_once_its_answer_is_done(client, monkeypatch):
    async def fake_rag(**kw):
        return _rag_result([_chunk(1)])

    monkeypatch.setattr(chat_api, "rag_query_stream", fake_rag)
    answering: set[str] = set()
    monkeypatch.setattr(chat_api, "_answering", answering)
    resp = client.post("/chat/message", json={"message": "sets?", "session_id": "S2"})
    assert [e for e, _ in _events(resp)][-1] == "done"
    assert answering == set()
