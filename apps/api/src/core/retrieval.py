import asyncio
import logging
import time

from src.core.embedding_provider import embed_query
from src.schema.rag import ChunkResponse, RetrievalResult
from src.utils.config import config

logger = logging.getLogger(__name__)

# Sentinel that disables the similarity floor on the deep fetch. We can't pass 0.0:
# retrieve_chunks resolves the threshold with `x or config.RAG_SIMILARITY_THRESHOLD`,
# and 0.0 is falsy, so it would snap back to 0.3. -1.0 is truthy AND below any real
# cosine similarity, so it lets every candidate through to the reranker.
_NO_FLOOR = -1.0


async def retrieve_chunks(
    query: str,
    top_k: int | None = None,
    category: str | None = None,
    similarity_threshold: float | None = None,
    ef_search: int | None = None,
) -> RetrievalResult:
    """Embed a query and retrieve the most relevant chunks from the vector DB.

    Args:
        query: The user's question.
        top_k: Number of chunks to return (defaults to config.RAG_TOP_K).
        category: Optional category filter (e.g. "nutrition"). None = all.
        similarity_threshold: Minimum cosine similarity (defaults to config.RAG_SIMILARITY_THRESHOLD).
        ef_search: Optional HNSW search beam width. None = leave the DB default (40)
            untouched. Set >= top_k for deep candidate fetches, else recall degrades
            past rank ~40 (approximate results).

    Returns:
        RetrievalResult with matched chunks, query text, and timing.
    """
    start = time.perf_counter()

    # 1. Embed the query
    embed_start = time.perf_counter()
    embedding = await embed_query(query)
    embedding_time_ms = (time.perf_counter() - embed_start) * 1000

    # 2. Call match_chunks RPC
    # Lazy import: keeps importing retrieval.py (and retrieve_reranked) free of the
    # supabase dependency, so offline unit tests run on the lean CI env without it.
    from src.db import get_supabase

    rpc_params = {
        "query_embedding": embedding,
        "match_count": top_k or config.RAG_TOP_K,
        "similarity_threshold": similarity_threshold or config.RAG_SIMILARITY_THRESHOLD,
        "filter_category": category,
    }
    if ef_search is not None:
        rpc_params["ef_search"] = ef_search
    # The supabase client is synchronous: run the RPC in a worker thread so it can't
    # block the event loop (which would stall concurrent requests, and serialize the
    # query rewrite that retrieve_reranked runs alongside this fetch).
    result = await asyncio.to_thread(
        lambda: get_supabase().rpc("match_chunks", rpc_params).execute()
    )

    # 3. Parse rows into ChunkResponse objects
    chunks = [ChunkResponse(**row) for row in result.data]

    # 4. Log results
    elapsed_ms = (time.perf_counter() - start) * 1000
    truncated_query = query[:80] + "..." if len(query) > 80 else query

    if chunks:
        sim_min = min(c.similarity for c in chunks)
        sim_max = max(c.similarity for c in chunks)
        logger.info(
            f"Retrieved {len(chunks)} chunks for \"{truncated_query}\" "
            f"(similarity {sim_min:.3f}-{sim_max:.3f}, {elapsed_ms:.0f}ms)"
        )
    else:
        logger.info(
            f"No chunks found for \"{truncated_query}\" ({elapsed_ms:.0f}ms)"
        )

    return RetrievalResult(
        chunks=chunks,
        query=query,
        retrieval_time_ms=elapsed_ms,
        embedding_time_ms=embedding_time_ms,
    )


async def retrieve_reranked(
    query: str,
    top_n: int | None = None,
    category: str | None = None,
    fetch_depth: int | None = None,
    ef_search: int | None = None,
    per_paper_cap: int | None = None,
    cap_margin: float | None = None,
    cap_normalize: bool | None = None,
    similarity_threshold: float | None = None,
    query_rewrite: bool | None = None,
    relevance_check: bool | None = None,
) -> RetrievalResult:
    """Deep-fetch + cross-encoder rerank + per-paper cap retrieval (Phase 2 step 9').

    The two-stage funnel: a wide bi-encoder fetch (`fetch_depth` candidates, no floor)
    feeds a cross-encoder that rescores for true relevance, then a per-paper cap breaks
    single-paper saturation, then we truncate to `top_n`.

    This is the single orchestration site shared by rag_query/rag_query_stream and the
    measurement scripts — keeping retrieve_chunks a pure vector primitive.

    Args:
        query: The user's question.
        top_n: Final chunk count (defaults to config.RERANK_TOP_N).
        category: Optional category filter. None = all.
        fetch_depth: Candidate pool size for the deep fetch (defaults to RERANK_FETCH_DEPTH).
        ef_search: HNSW beam width for the deep fetch (defaults to RERANK_EF_SEARCH).
            Must be >= fetch_depth or the pool's tail is approximate.
        per_paper_cap: Max chunks per paper in the final result (defaults to
            RERANK_PER_PAPER_CAP).
        similarity_threshold: Floor for the deep fetch. None defaults to
            config.RERANK_FETCH_THRESHOLD; a configured 0.0 means "no floor" and is
            translated to -1.0 (see _NO_FLOOR). The floor must be off so the reranker
            can rescue low-vector-similarity-but-relevant chunks.
        query_rewrite: Use the LLM retrieval rewrite (defaults to QUERY_REWRITE_ENABLED).
            The rewrite runs concurrently with the question's fetch; then the rewrite's
            pool is fetched, the two pools are RRF-fused to `fetch_depth`, every candidate
            is scored against the question AND the rewrite (two concurrent rerank calls),
            and chunks are ranked by the normalized blend (QUERY_REWRITE_WEIGHT on the
            question). If the rewrite fails, this is exactly the question-only path.
        relevance_check: Choose the final chunks with the LLM relevance check (defaults to
            RELEVANCE_CHECK_ENABLED; see relevance_check.py). The question's asks are split
            concurrently with stage 1; after reranking, the top RELEVANCE_CHECK_DEPTH
            candidates are graded per ask and selected by grade, then filled from the
            reranked order under a hard per-paper cap. If the check fails, the result is
            exactly the reranker-only selection below.

    Returns:
        RetrievalResult with the capped+reranked chunks, plus rerank timing.
    """
    # Imported here (not module-top) so importing retrieval.py never pulls flashrank —
    # keeps the lean CI path and vector-only callers free of the ONNX dependency.
    from src.core.reranker import (
        apply_per_paper_cap,
        apply_score_gated_cap,
        blend_scores,
        rerank,
        rrf_fuse,
        score_chunks,
    )

    top_n = top_n or config.RERANK_TOP_N
    fetch_depth = fetch_depth or config.RERANK_FETCH_DEPTH
    ef_search = ef_search or config.RERANK_EF_SEARCH
    per_paper_cap = per_paper_cap if per_paper_cap is not None else config.RERANK_PER_PAPER_CAP
    cap_margin = cap_margin if cap_margin is not None else config.RERANK_CAP_MARGIN
    cap_normalize = cap_normalize if cap_normalize is not None else config.RERANK_CAP_NORMALIZE
    floor = similarity_threshold if similarity_threshold is not None else config.RERANK_FETCH_THRESHOLD
    if floor == 0.0:
        floor = _NO_FLOOR

    use_rewrite = config.QUERY_REWRITE_ENABLED if query_rewrite is None else query_rewrite
    use_check = config.RELEVANCE_CHECK_ENABLED if relevance_check is None else relevance_check

    async def deep_fetch(q: str) -> RetrievalResult:
        return await retrieve_chunks(
            query=q,
            top_k=fetch_depth,
            category=category,
            similarity_threshold=floor,
            ef_search=ef_search,
        )

    # Stage 1: wide, unfiltered bi-encoder fetch (plus the rewrite and its pool, if on).
    # The question's fetch never waits on the rewrite: they run concurrently.
    stage1_start = time.perf_counter()
    # The ask split runs in the background until the check needs it, so it never delays
    # stage 1. split_asks never raises and is bounded by RELEVANCE_ASKS_TIMEOUT_S; if a
    # later stage raises or the request is cancelled, it is cancelled below.
    asks_task = None
    if use_check:
        from src.core.relevance_check import split_asks

        asks_task = asyncio.create_task(split_asks(query))
    try:
        rewrite = None
        rewrite_time_ms = 0.0
        if use_rewrite:
            from src.core.query_rewriter import rewrite_for_retrieval

            async def timed_rewrite():
                # Timed here, not inside the rewriter, so a failed or timed-out attempt is still
                # recorded (retrieval_rewrite None + rewrite_time_ms > 0 means "tried, failed").
                t0 = time.perf_counter()
                result = await rewrite_for_retrieval(query)
                return result, (time.perf_counter() - t0) * 1000

            fetch, (rewrite, rewrite_time_ms) = await asyncio.gather(deep_fetch(query), timed_rewrite())
        else:
            fetch = await deep_fetch(query)

        if rewrite is None:
            # Stage 2: cross-encoder rerank (whole pool), then per-paper cap, then truncate.
            rerank_start = time.perf_counter()
            # With the rewrite on, stage 1 also waited for the (failed) rewrite: report wall time.
            retrieval_time_ms = (
                (rerank_start - stage1_start) * 1000 if use_rewrite else fetch.retrieval_time_ms
            )
            embedding_time_ms = fetch.embedding_time_ms
            reranked = await rerank(query, fetch.chunks)
            rerank_time_ms = (time.perf_counter() - rerank_start) * 1000
            pool_size = len(fetch.chunks)
        else:
            try:
                fetch_rw = await deep_fetch(rewrite.text)
            except Exception as e:  # the extra fetch must not be able to fail the request
                logger.warning(f"Rewrite fetch failed ({type(e).__name__}: {e}); question pool only")
                fetch_rw = RetrievalResult(chunks=[], query=rewrite.text)
            pool = rrf_fuse(fetch.chunks, fetch_rw.chunks, limit=fetch_depth)
            retrieval_time_ms = (time.perf_counter() - stage1_start) * 1000  # wall time incl. rewrite
            embedding_time_ms = fetch.embedding_time_ms + fetch_rw.embedding_time_ms

            # Stage 2: score the fused pool against both strings, rank by the blend.
            rerank_start = time.perf_counter()
            s_q, s_rw = await asyncio.gather(
                score_chunks(query, pool), score_chunks(rewrite.text, pool), return_exceptions=True
            )
            if isinstance(s_q, BaseException):
                raise s_q  # the question's own scores are required, as on the question-only path
            if isinstance(s_rw, BaseException):
                # Scoring against the rewrite must not fail the request: rank the fused pool by
                # the question's scores alone (score_rewrite stays None in the trace).
                logger.warning(f"Rewrite scoring failed ({type(s_rw).__name__}: {s_rw}); "
                               f"ranking by question scores only")
                reranked = sorted(
                    (c.model_copy(update={"rerank_score": q, "score_question": q})
                     for c, q in zip(pool, s_q, strict=True)),
                    key=lambda c: c.rerank_score,
                    reverse=True,
                )
            else:
                blended = blend_scores(s_q, s_rw, config.QUERY_REWRITE_WEIGHT)
                reranked = sorted(
                    (
                        c.model_copy(update={"rerank_score": b, "score_question": q, "score_rewrite": r})
                        for c, b, q, r in zip(pool, blended, s_q, s_rw, strict=True)
                    ),
                    key=lambda c: c.rerank_score,
                    reverse=True,
                )
            rerank_time_ms = (time.perf_counter() - rerank_start) * 1000
            pool_size = len(pool)
        if per_paper_cap > 0 and cap_margin > 0:
            capped = apply_score_gated_cap(
                reranked, cap=per_paper_cap, margin=cap_margin, top_n=top_n, normalize=cap_normalize
            )
        else:
            capped = apply_per_paper_cap(reranked, cap=per_paper_cap, top_n=top_n)

        # Stage 3 (optional): LLM relevance check over the top candidates.
        asks = None
        relevance_applied = False
        relevance_time_ms = 0.0
        if use_check and reranked:
            from src.core.relevance_check import grade_candidates, select_by_grades

            check_start = time.perf_counter()
            asks = await asks_task
            candidates = reranked[: config.RELEVANCE_CHECK_DEPTH]
            grades = await grade_candidates(query, asks or [query], candidates)
            if grades is not None:
                capped = select_by_grades(
                    reranked, grades, n_asks=len(asks or [query]), top_n=top_n, cap=per_paper_cap
                )
                relevance_applied = True
            relevance_time_ms = (time.perf_counter() - check_start) * 1000
    except BaseException:
        # A failed or cancelled request (e.g. the chat's message gate skipping retrieval):
        # stop the ask split too, or it would run on as a paid call nobody reads.
        if asks_task is not None:
            asks_task.cancel()
        raise

    logger.info(
        f"Reranked {pool_size} candidates -> {len(capped)} chunks "
        f"(fetch_depth={fetch_depth}, ef_search={ef_search}, cap={per_paper_cap}, "
        f"cap_margin={cap_margin}, rerank={rerank_time_ms:.0f}ms, "
        f"rewrite={'on' if rewrite else ('failed' if use_rewrite else 'off')}, "
        f"check={'on' if relevance_applied else ('failed' if use_check else 'off')} "
        f"{relevance_time_ms:.0f}ms)"
    )

    return RetrievalResult(
        chunks=capped,
        query=query,
        retrieval_time_ms=retrieval_time_ms,
        embedding_time_ms=embedding_time_ms,
        rerank_time_ms=rerank_time_ms,
        retrieval_rewrite=rewrite.text if rewrite else None,
        rewrite_time_ms=rewrite_time_ms,
        candidate_ids=[c.chunk_id for c in reranked],
        retrieval_asks=asks,
        relevance_applied=relevance_applied,
        relevance_time_ms=relevance_time_ms,
    )
