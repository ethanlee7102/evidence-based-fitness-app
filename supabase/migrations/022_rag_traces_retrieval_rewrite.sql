-- Retrieval query rewrite observability (Dec 2026): the LLM research-term rewrite the
-- reranker also scored against, and how long it took. Per-chunk raw scores against the
-- question and the rewrite are stored inside retrieved_chunks (JSONB, no column needed).
-- retrieval_rewrite is NULL when the rewrite is disabled or failed (question-only path).
-- rewrite_time_ms overlaps retrieval_time_ms (the rewrite runs concurrently with the
-- question's vector fetch), so it is not added to total_time_ms.

ALTER TABLE rag_traces ADD COLUMN retrieval_rewrite TEXT;
ALTER TABLE rag_traces ADD COLUMN rewrite_time_ms INTEGER DEFAULT 0;
