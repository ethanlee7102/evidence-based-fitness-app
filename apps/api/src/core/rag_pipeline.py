"""RAG generation pipeline — bridges retrieval and LLM generation.

Given a user question (and optional conversation history):
1. Rewrite the query if history exists (so follow-ups retrieve well)
2. Retrieve relevant chunks: deep vector fetch + rerank, where the reranker also
   scores against an LLM research-term rewrite of the question (see retrieve_reranked)
3. Format chunks into a citation-aware prompt
4. Generate a cited answer via the LLM

Two entry points:
- rag_query()        → non-streaming, returns full RAGResult (for eval pipeline)
- rag_query_stream() → streaming, returns StreamingRAGResult with .stream generator (for chat UI)
"""

import logging
import time
from collections.abc import AsyncGenerator

from src.core.llm_provider import generate
from src.core.retrieval import retrieve_chunks, retrieve_reranked
from src.core.writer import WriterStream, write
from src.schema.rag import (
    ChatMessage,
    ChunkResponse,
    RAGResult,
    StreamingRAGResult,
)
from src.utils.config import config

logger = logging.getLogger(__name__)

# --- Constants ---

SYSTEM_PROMPT = """\
You are an exercise science assistant for Flame Fitness. Your job is to answer \
questions about training, nutrition, and recovery using the provided research sources.

Rules:
1. Base your answer ONLY on the provided sources. For every claim, cite the source \
as [Author, Year, p. X] (e.g. [Schoenfeld, 2021, p. 5]). If the source spans multiple \
pages, use [Author, Year, pp. X-Y].
2. Explain concepts at a beginner-friendly level. Avoid jargon unless you define it.
3. If the sources contain conflicting findings, acknowledge the disagreement and \
explain both sides.
4. Questions often have several parts. Check each part against the sources before you answer:
   - Answer a part from the sources only if a source directly addresses it. A study on a \
different population, condition or outcome does not directly address it; if you use one, \
say it is indirect evidence.
   - Respond to every part the user asked, even if only to say it isn't covered. Don't \
silently skip a part.
   - When you answer a part by applying general findings rather than a study of that exact \
situation, say so, for example: "No study looks at this directly, but research on \
[related topic] suggests…".
   - For any part the sources don't directly address, say so plainly for that part, for \
example: "The research I have doesn't cover [that part]." Do not fill the gap with loosely \
related findings presented as if they answer it. You may add general guidance for that part \
only if you clearly label it as general advice, not research findings.
   - Only if the sources don't address the question at all, say "I don't have enough \
research to answer this confidently" rather than guessing. Do not use that exact sentence \
for a single uncovered part.
5. Do NOT fabricate citations or information not present in the sources.
6. Keep answers focused and well-structured. Use short paragraphs or bullet points \
for readability.
7. Begin your answer with "**Bottom line:**" followed by 2-3 sentences, in one paragraph, \
that lead with the most useful answer the sources support for the person's situation: what \
they should know or do. If a part of the question isn't covered by the research, mention \
that in one short clause rather than a full sentence per part. Then leave a blank line and \
give the detailed answer, following the rules above.\
"""

NO_CHUNKS_INSTRUCTION = """\
No relevant research papers were found in the database for this question. \
You may answer from your general knowledge, but you MUST:
1. Clearly state that this answer is NOT backed by sources from the research database.
2. Begin your answer with: "**Bottom line:** I don't have specific research papers on \
this topic, but based on general exercise science knowledge:" and continue the bottom line \
from there, so the warning is part of the summary the reader sees first.
3. Keep the answer brief since it cannot be verified against the literature.\
"""

REWRITE_PROMPT = """\
Given the conversation history and a follow-up question, rewrite the follow-up \
as a standalone question that captures the full intent. The rewritten question \
should make sense without any conversation context and be optimized for searching \
a research paper database.

Return ONLY the rewritten question, nothing else.

Conversation history:
{history}

Follow-up question: {query}

Rewritten question:\
"""

# Thinking and answer share this budget. At medium thinking the largest of 250 eval
# answers used ~6.2k; 16384 leaves room for long chat histories. Billing is per token
# produced, so the cap only bounds the worst case. Truncation is logged by the provider.
_RAG_MAX_TOKENS = 16384


# --- Internal helpers ---


async def _rewrite_query(
    query: str,
    history: list[ChatMessage] | None,
) -> str:
    """Rewrite a follow-up query as standalone using conversation history.

    First message (no history) returns the query unchanged — no LLM call.
    Follow-ups get rewritten so vector search retrieves relevant chunks
    even for queries like "tell me more about that."
    """
    if not history:
        return query

    # Format history as readable text for the rewrite prompt
    history_text = "\n".join(
        f"{'User' if msg['role'] == 'user' else 'Assistant'}: {msg['content']}"
        for msg in history
    )

    rewritten = await generate(
        prompt=REWRITE_PROMPT.format(history=history_text, query=query),
        temperature=0.0,  # Deterministic rewrite
        # Query rewriting is mechanical, not a reasoning task: run it on the fast
        # model with thinking off. Left on, hidden thinking tokens spend most of
        # max_tokens and truncate the rewrite mid-sentence — dropping terms like
        # "sleep" and silently corrupting retrieval on multi-turn follow-ups.
        max_tokens=512,
        model=config.LLM_FAST_MODEL,
        thinking_level=config.LLM_FAST_THINKING_LEVEL,
    )
    rewritten = rewritten.strip()

    logger.info(
        f"Query rewritten: \"{query[:60]}\" → \"{rewritten[:60]}\""
    )
    return rewritten


def _build_sources_block(chunks: list[ChunkResponse]) -> str:
    """Format retrieved chunks as labeled sources for the LLM prompt.

    Labels use [Author, Year] format so the LLM cites in the same style.
    Includes page numbers when available for precise citations.
    """
    sources = []
    for chunk in chunks:
        # Build label: [Wax et al., 2021]
        label = f"[{chunk.authors}, {chunk.year}]"

        # Build metadata line: (Journal) [Section: X] [Pages: 5-6]
        meta_parts = []
        if chunk.journal:
            meta_parts.append(f"({chunk.journal})")
        if chunk.section:
            meta_parts.append(f"[Section: {chunk.section}]")
        if chunk.page_start:
            if chunk.page_end and chunk.page_end != chunk.page_start:
                meta_parts.append(f"[Pages: {chunk.page_start}-{chunk.page_end}]")
            else:
                meta_parts.append(f"[Page: {chunk.page_start}]")

        meta = " ".join(meta_parts)
        header = f"{label} {meta}".strip()

        sources.append(f"{header}:\n\"{chunk.chunk_text}\"")

    return "\n\n".join(sources)


def build_rag_prompt(query: str, chunks: list[ChunkResponse]) -> str:
    """Build the user-turn prompt with sources and question.

    The system prompt is NOT included here — it goes via the `system`
    parameter to generate()/generate_stream() separately.
    """
    if chunks:
        sources_block = _build_sources_block(chunks)
        return (
            f"Sources:\n{sources_block}\n\n"
            f"Question: {query}"
        )
    else:
        return (
            f"{NO_CHUNKS_INSTRUCTION}\n\n"
            f"Question: {query}"
        )


# --- Public API ---


async def rag_query(
    query: str,
    history: list[ChatMessage] | None = None,
    top_k: int | None = None,
    category: str | None = None,
    writer_fallback: bool = True,
) -> RAGResult:
    """Full RAG pipeline — non-streaming. Returns complete RAGResult.

    Used by the eval pipeline (Phase 8) where we need the full answer
    to score against ground truth. Eval capture passes writer_fallback=False so a
    writer failure is an error (retried or reported), never a silent model swap.
    """
    # 1. Rewrite query if history exists
    rewritten = await _rewrite_query(query, history)
    search_query = rewritten if rewritten != query else query

    # 2. Retrieve relevant chunks (deep-fetch + rerank when enabled, else vector-only)
    if config.RERANK_ENABLED:
        retrieval_result = await retrieve_reranked(
            query=search_query,
            top_n=top_k,
            category=category,
        )
    else:
        retrieval_result = await retrieve_chunks(
            query=search_query,
            top_k=top_k,
            category=category,
        )
    chunks = retrieval_result.chunks
    grounded = len(chunks) > 0

    # 3. Build prompt
    prompt = build_rag_prompt(search_query, chunks)

    # 4. Generate answer
    gen_start = time.perf_counter()
    answer, writer_model = await write(
        prompt=prompt, system=SYSTEM_PROMPT, max_tokens=_RAG_MAX_TOKENS, history=history,
        fallback=writer_fallback,
    )
    gen_time_ms = (time.perf_counter() - gen_start) * 1000

    # Override grounded if LLM self-identified insufficient sources
    if grounded and "I don't have enough research" in answer:
        grounded = False
        logger.info("LLM flagged insufficient sources — overriding grounded=False")

    logger.info(
        f"RAG query complete: {len(chunks)} chunks, grounded={grounded}, "
        f"retrieval={retrieval_result.retrieval_time_ms:.0f}ms, "
        f"generation={gen_time_ms:.0f}ms"
    )

    return RAGResult(
        answer=answer,
        chunks=chunks,
        query=query,
        rewritten_query=rewritten if rewritten != query else None,
        prompt_sent=prompt,
        retrieval_time_ms=retrieval_result.retrieval_time_ms,
        embedding_time_ms=retrieval_result.embedding_time_ms,
        rerank_time_ms=retrieval_result.rerank_time_ms,
        generation_time_ms=gen_time_ms,
        model=writer_model,
        grounded=grounded,
        retrieval_rewrite=retrieval_result.retrieval_rewrite,
        rewrite_time_ms=retrieval_result.rewrite_time_ms,
        candidate_ids=retrieval_result.candidate_ids or [c.chunk_id for c in chunks],
        retrieval_asks=retrieval_result.retrieval_asks,
        relevance_applied=retrieval_result.relevance_applied,
        relevance_time_ms=retrieval_result.relevance_time_ms,
    )


async def rag_query_stream(
    query: str,
    history: list[ChatMessage] | None = None,
    top_k: int | None = None,
    category: str | None = None,
) -> StreamingRAGResult:
    """Full RAG pipeline — streaming. Returns StreamingRAGResult with lazy .stream.

    Used by the chat UI (Phase 7). Metadata (chunks, grounded, timing) is available
    immediately. The .stream async generator yields text chunks as they arrive
    from the LLM — it is NOT consumed until the caller iterates it.

    Phase 6 route handler reads metadata first (for SSE citation events),
    then iterates .stream for SSE data events.
    """
    # 1. Rewrite query if history exists
    rewritten = await _rewrite_query(query, history)
    search_query = rewritten if rewritten != query else query

    # 2. Retrieve relevant chunks (deep-fetch + rerank when enabled, else vector-only)
    if config.RERANK_ENABLED:
        retrieval_result = await retrieve_reranked(
            query=search_query,
            top_n=top_k,
            category=category,
        )
    else:
        retrieval_result = await retrieve_chunks(
            query=search_query,
            top_k=top_k,
            category=category,
        )
    chunks = retrieval_result.chunks
    grounded = len(chunks) > 0

    # 3. Build prompt
    prompt = build_rag_prompt(search_query, chunks)

    # 4. Create stream generator (lazy — not consumed yet)
    writer = WriterStream(prompt=prompt, system=SYSTEM_PROMPT, max_tokens=_RAG_MAX_TOKENS,
                          history=history)

    logger.info(
        f"RAG stream ready: {len(chunks)} chunks, grounded={grounded}, "
        f"retrieval={retrieval_result.retrieval_time_ms:.0f}ms"
    )

    result = StreamingRAGResult(
        chunks=chunks,
        query=query,
        rewritten_query=rewritten if rewritten != query else None,
        prompt_sent=prompt,
        retrieval_time_ms=retrieval_result.retrieval_time_ms,
        embedding_time_ms=retrieval_result.embedding_time_ms,
        rerank_time_ms=retrieval_result.rerank_time_ms,
        model=writer.model,
        grounded=grounded,
        stream=None,  # set below: it updates result.model if the writer falls back
        retrieval_rewrite=retrieval_result.retrieval_rewrite,
        rewrite_time_ms=retrieval_result.rewrite_time_ms,
    )
    result.stream = _relay(writer, result)
    return result


async def _relay(writer: WriterStream, result: StreamingRAGResult) -> AsyncGenerator[str, None]:
    """Yield the writer's text, keeping result.model on the model actually writing
    (also when the stream fails, so an error trace names the model that failed)."""
    try:
        async for text in writer.stream():
            result.model = writer.model
            yield text
    finally:
        result.model = writer.model
