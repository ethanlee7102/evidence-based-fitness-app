-- NOTE (2026-12-13, migration 028): match_chunks also has `search_path = public` and
-- EXECUTE for service_role only, set by 028. A redefinition must repeat both.
-- Fix slow / timing-out vector search (Dec 2026, 24k chunks).
--
-- Two problems, measured with EXPLAIN (ANALYZE, BUFFERS) on the production project:
--
-- 1. match_chunks often skipped the HNSW index. plpgsql caches a generic plan after a few
--    calls; for that plan the planner misjudges `filter_category IS NULL OR ...` (estimates
--    ~775 matching chunks) and picks a nested-loop over papers + sort, i.e. an exact scan of
--    every chunk's embedding (~140 MB of TOAST). Cold, that took seconds and sometimes hit the
--    8 s statement_timeout of the API roles. Fix: plan every call with its real parameters
--    (plan_cache_mode = force_custom_plan), so the index is always used.
--
-- 2. The float32 HNSW index (196 MB, fragmented by incremental ingestion) did not fit in the
--    224 MB shared_buffers alongside everything else, so index searches read from disk
--    (~1.5 ms/page, 2-4k pages for a cold query). Fix: an HNSW index over a half-precision
--    copy of the embedding (63 MB freshly built). The stored embedding stays float32 and the
--    returned similarity is still computed at full precision.
--
-- Validated on the 243 held-out v2 questions (exact float32 top-150 as ground truth):
--   float16 vs float32 exact top-150 overlap 99.99%; 0 of today's 1,215 final top-5 chunks
--   lost. halfvec HNSW at ef_search 1000: 99.90% overlap (old index at 500: 99.70%),
--   p50 111 ms, p90 150 ms, max 481 ms, 0 timeouts (old path: p50 ~600 ms, max 6-9 s,
--   timeouts). The app's RERANK_EF_SEARCH moves 500 -> 1000 with this migration.
--
-- The ORDER BY must match the index expression exactly (embedding::halfvec(1024)), or the
-- planner cannot use the index.
--
-- Known limitation (pre-existing, unchanged here): with a non-null filter_category the
-- category filter is applied after the HNSW scan, which returns at most ef_search rows
-- (hnsw.iterative_scan is off), so a rare category can yield fewer than match_count rows,
-- and the planner may choose an exact scan of that category instead of the index. The web
-- client never sends a category today; if it starts to, enable hnsw.iterative_scan in this
-- function and re-measure.

-- Built ahead of this migration (idempotent here). m / ef_construction match the old index.
CREATE INDEX IF NOT EXISTS chunks_embedding_half_idx ON chunks
    USING hnsw ((embedding::halfvec(1024)) halfvec_cosine_ops)
    WITH (m = 16, ef_construction = 64);

DROP INDEX IF EXISTS chunks_embedding_idx;

-- Same signature and result shape as migration 015: CREATE OR REPLACE is allowed.
CREATE OR REPLACE FUNCTION match_chunks(
    query_embedding VECTOR(1024),
    match_count INTEGER DEFAULT 5,
    similarity_threshold FLOAT DEFAULT 0.3,
    filter_category TEXT DEFAULT NULL,
    ef_search INTEGER DEFAULT NULL
)
RETURNS TABLE (
    chunk_id UUID,
    paper_id UUID,
    chunk_text TEXT,
    section TEXT,
    chunk_index INTEGER,
    page_start INTEGER,
    page_end INTEGER,
    token_count INTEGER,
    similarity FLOAT,
    title TEXT,
    authors TEXT,
    year INTEGER,
    journal TEXT,
    doi TEXT,
    url TEXT,
    category TEXT,
    study_type TEXT
)
LANGUAGE plpgsql
SET plan_cache_mode = force_custom_plan
AS $$
BEGIN
    -- Widen the HNSW search beam when requested. Because the function has a SET clause,
    -- this setting is reverted when the function returns (it no longer leaks into the
    -- rest of the caller's transaction, unlike migration 015).
    IF ef_search IS NOT NULL THEN
        PERFORM set_config('hnsw.ef_search', ef_search::text, true);
    END IF;

    RETURN QUERY
    SELECT
        c.id AS chunk_id,
        c.paper_id,
        c.text AS chunk_text,
        c.section,
        c.chunk_index,
        c.page_start,
        c.page_end,
        c.token_count,
        1 - (c.embedding <=> query_embedding) AS similarity,
        p.title,
        p.authors,
        p.year,
        p.journal,
        p.doi,
        p.url,
        p.category,
        p.study_type
    FROM chunks c
    JOIN papers p ON c.paper_id = p.id
    WHERE
        (filter_category IS NULL OR p.category = filter_category)
        AND 1 - (c.embedding <=> query_embedding) > similarity_threshold
    ORDER BY c.embedding::halfvec(1024) <=> query_embedding::halfvec(1024)
    LIMIT match_count;
END;
$$;

-- Temporary functions used for the comparison above.
DROP FUNCTION IF EXISTS match_chunks_halfvec_test(VECTOR(1024), INTEGER, FLOAT, TEXT, INTEGER);
DROP FUNCTION IF EXISTS match_chunks_fullvec_test(VECTOR(1024), INTEGER, FLOAT, TEXT, INTEGER);

NOTIFY pgrst, 'reload schema';
