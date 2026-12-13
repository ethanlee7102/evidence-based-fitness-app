-- Message gate observability (Dec 2026): which route a chat message took.
-- 'research' = retrieval + cited answer; 'small_talk' / 'off_topic' = the message gate's
-- short reply with no retrieval (src/core/message_gate.py). Those rows have no chunks and
-- grounded IS NULL (not "ungrounded"): filter on route = 'research' for answer analysis.
-- Rows written before this column existed were all research answers.

ALTER TABLE rag_traces ADD COLUMN route TEXT NOT NULL DEFAULT 'research';
