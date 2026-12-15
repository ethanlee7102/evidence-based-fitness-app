"""Chat API — SSE streaming, session management, and observability.

Main endpoint: POST /chat/message — streams RAG responses via SSE.
Also provides session CRUD for history management.
"""

import asyncio
import json
import logging
import re
import time
from typing import AsyncIterator, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.api.errors import chat_failure_code, error_body
from src.core.bottom_line import BottomLineStreamSplitter
from src.core.llm_provider import generate
from src.core.provider_errors import alert_if_account_problem
from src.core.rag_pipeline import rag_query_stream
from src.core.trace_logger import log_trace
from src.schema.rag import (
    ChatMessageRequest,
    CitationPayload,
    MessageResponse,
    SessionResponse,
)
from src.service.chat_service import ChatService
from src.service.chat_usage import ChatUsage, charge_chat, get_chat_usage, refund_chat
from src.utils.auth import get_current_token, get_current_user
from src.utils.config import config
from src.utils.ratelimit import chat_rate_ok, record_chat
from src.utils.tasks import keep_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


# --- SSE helpers ---

# Sessions with an answer being written on this instance. A second question in one of
# them is refused (409) until that answer is saved: saved in between, it would sit
# before the first answer and the conversation would read out of order for good.
# Per instance only; enough for one API instance, and for one visitor's tabs on it.
_answering: set[str] = set()


def _detached(
    events: AsyncIterator[str],
    label: str,
    *,
    on_cancel: Optional[Callable[[], None]] = None,
    on_finish: Optional[Callable[[], None]] = None,
) -> AsyncIterator[str]:
    """Run `events` to the end in its own task and relay them while the client listens.

    A client that disconnects (the visitor opened another chat or left) cancels only the
    relay: the answer is still written, saved and traced, as the question was saved and
    charged before streaming began. The app shows it when the visitor comes back.
    `on_cancel` runs if the work itself is cancelled (server shutdown) before it ends;
    `on_finish` runs once it has ended, however it ended.
    """
    queue: asyncio.Queue[Optional[str]] = asyncio.Queue()

    async def produce() -> None:
        try:
            async for event in events:
                queue.put_nowait(event)
        except asyncio.CancelledError:
            if on_cancel:
                on_cancel()
            raise
        except Exception:  # noqa: BLE001 - the generator handles its own errors; this is a last resort
            logger.exception(f"Chat stream failed outside its error handling ({label})")
            # End with an error the client understands, not a bare close (which it would
            # read as a dropped connection and wait for an answer that isn't coming).
            queue.put_nowait(_sse_event("error", error_body("internal")))
        finally:
            queue.put_nowait(None)
            if on_finish:
                on_finish()

    keep_task(produce())

    async def relay() -> AsyncIterator[str]:
        while (event := await queue.get()) is not None:
            yield event

    return relay()


def _sse_event(event: str, data: dict) -> str:
    """Format a single SSE event."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _chunks_to_citations(chunks) -> list[dict]:
    """Convert ChunkResponse list to CitationPayload dicts for SSE + JSONB storage."""
    seen = set()
    citations = []
    for c in chunks:
        if c.chunk_id in seen:
            continue
        seen.add(c.chunk_id)
        citations.append(
            CitationPayload(
                chunk_id=c.chunk_id,
                title=c.title,
                authors=c.authors,
                year=c.year,
                category=c.category,
                similarity=c.similarity,
                journal=c.journal,
                doi=c.doi,
                section=c.section,
                page_start=c.page_start,
                page_end=c.page_end,
            ).model_dump()
        )
    return citations


def _clean_title(raw: str) -> str:
    """Clean LLM-generated title: strip quotes, preamble, truncate to 60 chars."""
    # Remove common LLM preamble patterns
    cleaned = re.sub(r'^(title:\s*|here\'s a title:\s*)', '', raw, flags=re.IGNORECASE)
    # Strip surrounding quotes
    cleaned = cleaned.strip().strip('"').strip("'").strip()
    # Truncate
    if len(cleaned) > 60:
        cleaned = cleaned[:57] + "..."
    return cleaned


async def _generate_title(
    query: str,
    answer_preview: str,
    session_id: str,
    chat: ChatService,
) -> None:
    """Generate a session title from the first Q&A. Fire-and-forget."""
    try:
        prompt = (
            f"Generate a short, descriptive title (3-8 words) for a conversation "
            f"that starts with this question and answer.\n\n"
            f"Question: {query}\n"
            f"Answer preview: {answer_preview[:300]}\n\n"
            f"Return ONLY the title, nothing else."
        )
        # Titling is a mechanical call: fast model, thinking off. Otherwise
        # thinking tokens consume the tiny max_tokens budget before any title text
        # is produced, yielding a mid-word fragment or an empty string (which leaves
        # the session stuck on its "New Chat" default).
        raw_title = await generate(
            prompt=prompt,
            temperature=0.7,
            max_tokens=64,
            model=config.LLM_FAST_MODEL,
            thinking_level=config.LLM_FAST_THINKING_LEVEL,
        )
        title = _clean_title(raw_title)
        if title:
            chat.update_session_title(session_id, title)
            logger.info(f"Auto-titled session {session_id}: \"{title}\"")
    except Exception as e:
        logger.error(f"Failed to generate title for session {session_id}: {e}")


def _limit_reached(code: str, usage: Optional[ChatUsage] = None) -> JSONResponse:
    """A 429 in the shared error shape (src/api/errors.py) + the account's count."""
    return JSONResponse(
        status_code=429,
        content=error_body(code, usage=usage.as_dict() if usage else None),
    )


# --- Endpoints ---


@router.post("/message")
async def send_message(
    request: Request,
    body: ChatMessageRequest,
    user_id: str = Depends(get_current_user),
    token: str = Depends(get_current_token),
):
    """Main SSE streaming endpoint.

    Creates session if needed, retrieves relevant chunks, streams LLM response,
    saves messages, logs trace, and generates title — all in one request.
    """
    chat = ChatService(token)
    session_id = body.session_id

    # 1. An existing session must belong to the caller (checked first: a bad session
    # shouldn't consume a unit).
    session = None
    if session_id:
        session = chat.get_session(session_id, user_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
        if session_id in _answering:
            return JSONResponse(status_code=409, content=error_body("answer_in_progress"))

    # 2. Abuse controls, before any paid call and before a new session is created (a
    # refused first message mustn't leave an empty chat behind). Every message counts,
    # small talk included (the gate and the retrieval started alongside it are paid).
    # The OWNER account skips all of them so personal testing doesn't eat the budget.
    #   a. Per-IP throttle (best-effort, in-memory per instance). Checked first, but its
    #      unit is only taken once the chat is charged, so refused retries don't use
    #      up a shared IP's budget.
    #   b. Per-account daily cap + global daily ceiling, counted together in the DB:
    #      the hard caps. One unit covers the gate, rewrite, embed, rerank, writer
    #      and title of this message.
    usage: Optional[ChatUsage] = None
    if user_id != config.OWNER_USER_ID:
        if not chat_rate_ok(request):
            return _limit_reached("ip_limit")
        charge = charge_chat(user_id)
        if not charge.allowed:
            return _limit_reached(charge.reason, charge.usage)
        record_chat(request)
        usage = charge.usage

    # Steps 3-5 write to the DB. If one fails after the chat was charged, give the unit
    # back (nothing was answered) and let the app-wide handler send the error.
    try:
        # 3. Create the session if needed
        is_new_session = session is None
        if is_new_session:
            session = chat.create_session(user_id)
            session_id = session["id"]

        needs_title = not session.get("title")

        # 4. Get history BEFORE saving user message (so current message isn't in history)
        history = None
        if not is_new_session:
            history = chat.get_recent_messages(session_id, user_id, limit=10)
            if not history:
                history = None

        # 5. Save user message + bump timestamp
        chat.save_message(session_id, "user", body.message)
        chat.update_session_timestamp(session_id)
    except Exception:
        if usage is not None:
            refund_chat(user_id)
        raise

    # 6. Stream the SSE response. Retrieval runs INSIDE the stream, so the client gets
    # progress immediately instead of a silent ~5s (retrieval + relevance check) and a
    # further silent wait while the writer thinks before its first token:
    #   session? -> status(searching) -> citations -> status(writing) -> data* -> done
    async def event_stream():
        rag_result = None
        citations: list[dict] = []
        gen_start = time.perf_counter()
        answer_parts = []
        error_detail: Optional[str] = None
        splitter = BottomLineStreamSplitter()

        try:
            # Session event (only for new sessions)
            if is_new_session:
                yield _sse_event("session", {"session_id": session_id, "title": None})

            yield _sse_event("status", {"stage": "searching"})
            rag_result = await rag_query_stream(
                query=body.message,
                history=history,
                category=body.category,
            )
            citations = _chunks_to_citations(rag_result.chunks)

            # A research answer: citations (before text), then a status while the writer
            # thinks before its first token. Small talk / off topic (the message gate's
            # reply) has no research behind it: no citations, no "no research found" note.
            if rag_result.route == "research":
                yield _sse_event("citations", {
                    "chunks": citations,
                    "grounded": rag_result.grounded,
                })
                yield _sse_event("status", {"stage": "writing", "sources": len(citations)})
            gen_start = time.perf_counter()

            # Stream text chunks. An answer that opens with "Bottom line:" sends that paragraph
            # once as a `bottom_line` event, then the rest as `data`; the saved message keeps
            # the full text (the API splits it again on read).
            async for text_chunk in rag_result.stream:
                answer_parts.append(text_chunk)
                for event, text in splitter.feed(text_chunk):
                    yield _sse_event(event, {"text": text})
            for event, text in splitter.finish():
                yield _sse_event(event, {"text": text})

        except Exception as e:
            error_detail = f"{type(e).__name__}: {e}"
            code = chat_failure_code(e, answered=bool(answer_parts))
            logger.error(f"Stream error [{code}] for session {session_id}: {error_detail}")
            alert_if_account_problem(e, f"chat session {session_id}")
            # Nothing is saved for a failed answer, so it doesn't count against the visitor's
            # daily questions (the global ceiling still counts it: it was paid for).
            if usage is not None:
                refund_chat(user_id)
            # Show what was written before the failure (held back by the splitter), as before.
            for event, text in splitter.flush():
                yield _sse_event(event, {"text": text})
            yield _sse_event("error", error_body(code))

        gen_time_ms = (time.perf_counter() - gen_start) * 1000
        full_answer = "".join(answer_parts)

        if error_detail and rag_result is None:
            # Retrieval failed before anything was generated: trace the error alone.
            log_trace(
                user_id=user_id,
                session_id=session_id,
                message_id="",
                query=body.message,
                rewritten_query=None,
                chunks=[],
                answer="",
                model=config.LLM_MODEL,
                grounded=False,
                retrieval_time_ms=0.0,
                embedding_time_ms=0.0,
                rerank_time_ms=0.0,
                generation_time_ms=0.0,
                error=error_detail,
            )
            return

        if error_detail:
            # Don't save partial answer — log trace with error
            log_trace(
                user_id=user_id,
                session_id=session_id,
                message_id="",
                query=body.message,
                rewritten_query=rag_result.rewritten_query,
                chunks=rag_result.chunks,
                answer=full_answer,
                model=rag_result.model,
                grounded=rag_result.grounded,
                retrieval_time_ms=rag_result.retrieval_time_ms,
                embedding_time_ms=rag_result.embedding_time_ms,
                rerank_time_ms=rag_result.rerank_time_ms,
                generation_time_ms=gen_time_ms,
                error=error_detail,
                retrieval_rewrite=rag_result.retrieval_rewrite,
                rewrite_time_ms=rag_result.rewrite_time_ms,
            )
            return

        # Save assistant message. The visitor has already read the answer, so a failed save
        # is reported as an error (it won't be in their history) rather than left hanging.
        try:
            assistant_msg = chat.save_message(
                session_id, "assistant", full_answer, citations=citations
            )
        except Exception as e:
            logger.error(f"Saving the answer failed for session {session_id}: "
                         f"{type(e).__name__}: {e}")
            yield _sse_event("error", error_body("internal"))
            return
        message_id = assistant_msg["id"]

        # Done event (+ the account's remaining questions today; null for the owner)
        yield _sse_event("done", {
            "message_id": message_id,
            "usage": usage.as_dict() if usage else None,
        })

        # Fire-and-forget: log trace
        log_trace(
            user_id=user_id,
            session_id=session_id,
            message_id=message_id,
            query=body.message,
            rewritten_query=rag_result.rewritten_query,
            chunks=rag_result.chunks,
            answer=full_answer,
            model=rag_result.model,
            # A gated reply (small talk / off topic) didn't look for research: NULL, not False.
            grounded=rag_result.grounded if rag_result.route == "research" else None,
            retrieval_time_ms=rag_result.retrieval_time_ms,
            embedding_time_ms=rag_result.embedding_time_ms,
            rerank_time_ms=rag_result.rerank_time_ms,
            generation_time_ms=gen_time_ms,
            retrieval_rewrite=rag_result.retrieval_rewrite,
            rewrite_time_ms=rag_result.rewrite_time_ms,
            route=rag_result.route,
        )

        # Fire-and-forget: title the session from its first research Q&A (not from small
        # talk: a chat that opens with "hi" is named after the first real question).
        if needs_title and rag_result.route == "research" and full_answer:
            keep_task(_generate_title(body.message, full_answer, session_id, chat))

    # Marked here, with no await since the check at the top: no other request on this
    # instance can run in between.
    _answering.add(session_id)
    return StreamingResponse(
        _detached(
            event_stream(),
            f"session {session_id}",
            # Cancelled before the answer was saved (only a cancellation can stop it now,
            # i.e. a server shutdown): nothing was answered, so give the unit back.
            on_cancel=(lambda: refund_chat(user_id)) if usage is not None else None,
            on_finish=lambda: _answering.discard(session_id),
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/usage")
async def chat_usage(user_id: str = Depends(get_current_user)):
    """Today's chat allowance for the current account: used, limit, remaining and
    when it resets. `limit` is null for the owner account, which has no limit."""
    if user_id == config.OWNER_USER_ID:
        return {"used": 0, "limit": None, "remaining": None, "resets_at": None}
    return get_chat_usage(user_id).as_dict()


@router.get("/sessions", response_model=list[SessionResponse])
async def list_sessions(user_id: str = Depends(get_current_user),
    token: str = Depends(get_current_token)):
    """List all chat sessions for the current user, newest first."""
    chat = ChatService(token)
    return chat.get_sessions(user_id)


@router.get("/sessions/{session_id}", response_model=SessionResponse)
async def get_session(session_id: str, user_id: str = Depends(get_current_user),
    token: str = Depends(get_current_token)):
    """Get a single chat session."""
    chat = ChatService(token)
    session = chat.get_session(session_id, user_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.get("/sessions/{session_id}/messages", response_model=list[MessageResponse])
async def get_messages(session_id: str, user_id: str = Depends(get_current_user),
    token: str = Depends(get_current_token)):
    """Get all messages for a session, oldest first."""
    chat = ChatService(token)
    # Verify session exists and belongs to user
    session = chat.get_session(session_id, user_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return chat.get_messages(session_id, user_id, limit=50)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, user_id: str = Depends(get_current_user),
    token: str = Depends(get_current_token)):
    """Delete a chat session and all its messages (FK cascade)."""
    chat = ChatService(token)
    deleted = chat.delete_session(session_id, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"detail": "Session deleted"}
