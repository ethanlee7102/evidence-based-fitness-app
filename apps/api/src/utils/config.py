import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from api directory
env_path = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(env_path)


class Config:
    # Supabase
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_SECRET_KEY: str = os.getenv("SUPABASE_SECRET_KEY", "")
    # Anon/publishable key - used to build per-request, RLS-scoped user clients
    # (the service key would bypass RLS). Public value; same as the frontend's.
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "")

    # CORS - comma-separated allowed origins. Localhost for dev; set to the
    # deployed frontend origin in prod. allow_credentials=True forbids "*".
    CORS_ALLOWED_ORIGINS: str = os.getenv(
        "CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173"
    )

    # Public-demo abuse controls (see src/api/chat.py). Every chat message counts,
    # small talk included: each one makes paid calls (the gate, and the rewrite +
    # embedding that start alongside it).
    # Global daily ceiling: the hard cap on the bill. Worst case per day is about
    # this many chats x the cost of one (see apps/api/results/COST-LIMITS.md).
    DEMO_DAILY_CHAT_CEILING: int = int(os.getenv("DEMO_DAILY_CHAT_CEILING", "100"))
    # Per-account daily cap (DB-backed, so it survives restarts and is shared by
    # all instances). Anonymous accounts can be rotated: the IP cap and the global
    # ceiling stay as backstops.
    DEMO_USER_DAILY_CHAT_LIMIT: int = int(os.getenv("DEMO_USER_DAILY_CHAT_LIMIT", "10"))
    # Optional: this user id is exempt from all chat limits so owner testing
    # doesn't consume the public demo's budget. Empty = no exemption.
    OWNER_USER_ID: str = os.getenv("OWNER_USER_ID", "")
    # Per-IP cap (`limits` window, in-memory per instance). Above the account cap
    # so a shared IP (an office, a household) still fits a few visitors.
    DEMO_CHAT_RATE: str = os.getenv("DEMO_CHAT_RATE", "40/day")
    # How many proxies in front of the API append to X-Forwarded-For. The client
    # IP is the entry this many places from the RIGHT: everything to its left was
    # sent by the client and can be forged. App Runner = 1; 0 = no proxy (use the
    # socket peer and ignore the header).
    TRUSTED_PROXY_HOPS: int = int(os.getenv("TRUSTED_PROXY_HOPS", "1"))

    # Interactive API docs (/docs, /redoc, /openapi.json). Off unless
    # API_DOCS_ENABLED=true (set in the local .env for development): a production deploy
    # that forgets the variable doesn't publish a map of its endpoints.
    API_DOCS_ENABLED: bool = os.getenv("API_DOCS_ENABLED", "false").strip().lower() == "true"

    @staticmethod
    def cors_origins() -> list[str]:
        return [
            o.strip()
            for o in Config.CORS_ALLOWED_ORIGINS.split(",")
            if o.strip()
        ]

    # Embedding (Voyage AI)
    VOYAGE_API_KEY: str = os.getenv("VOYAGE_API_KEY", "")
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "voyage-4-large")
    EMBEDDING_DIMENSIONS: int = int(os.getenv("EMBEDDING_DIMENSIONS", "1024"))
    EMBEDDING_BATCH_SIZE: int = int(os.getenv("EMBEDDING_BATCH_SIZE", "200"))

    # LLMs: Claude writer + Gemini fallback, fast path and judge
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "google")
    # Pinned model roles, each with its own thinking setting. Gemini thinking is set by
    # `thinkingLevel` (minimal/low/medium/high/xhigh, model-dependent); the Gemini
    # 2.5-era `thinkingBudget` is rejected (3.5 Flash-Lite) or silently ignored
    # (4 Hydrogen). An empty level omits thinkingConfig.
    # - LLM_MODEL: the answer writer (chat + eval fixtures), routed by prefix in
    #   src/core/writer.py: claude-* via Anthropic at LLM_EFFORT, else Gemini at
    #   LLM_THINKING_LEVEL. Dec 2026 (ROADMAP #40): Claude Sonnet 5.5 @ medium replaced
    #   Gemini 4 Hydrogen @ medium. Eval v3, frozen passages, Hydrogen judge, paired:
    #   answer +3.2 ±2.1 (half A), -1.0 ±1.9 (held-out half B) = a tie on quality; the
    #   first word comes ~8s sooner (writer only, 10 q: 4.8s vs 12.7s avg); ~3.6c vs
    #   ~3.8c/chat. Sonnet at low effort may lose facts (-3.7 ±3.0, half A).
    #   LLM_MODEL=gemini-4-hydrogen reverts.
    LLM_MODEL: str = os.getenv("LLM_MODEL", "claude-sonnet-5-5")
    # Effort for a Claude writer: output_config.effort (low|medium|high|xhigh|max).
    # Pinned explicitly: Sonnet 5.5's default is high.
    LLM_EFFORT: str = os.getenv("LLM_EFFORT", "medium").strip().lower()
    # Thinking level for a Gemini writer (LLM_MODEL or the fallback). `medium` (was
    # `low`) on Hydrogen: answer +5.1 ±1.9 on held-out questions (ROADMAP #39).
    # Hydrogen does not accept `minimal`.
    LLM_THINKING_LEVEL: str = os.getenv("LLM_THINKING_LEVEL", "medium")
    # - LLM_FALLBACK_MODEL: writes the answer when LLM_MODEL fails before its first
    #   text (outage, error, timeout, refusal, missing key), so the chat survives a
    #   provider outage. A different provider from LLM_MODEL on purpose. "" disables.
    LLM_FALLBACK_MODEL: str = os.getenv("LLM_FALLBACK_MODEL", "gemini-4-hydrogen")
    # - LLM_FAST_MODEL: mechanical calls (query rewrite, chat auto-title). Run
    #   with thinking off (`minimal`) so hidden thinking can't eat their small
    #   max_tokens and truncate the output.
    LLM_FAST_MODEL: str = os.getenv("LLM_FAST_MODEL", "gemini-3.5-flash-lite")
    LLM_FAST_THINKING_LEVEL: str = os.getenv("LLM_FAST_THINKING_LEVEL", "minimal")
    # - JUDGE_MODEL: the eval judge, pinned separately from LLM_MODEL so a
    #   writer swap can't silently change the judge (which is what the Dec
    #   2026 gemini-2.5-flash reroute did). A judge change = a new baseline.
    #   Kept on a different model family from the writer (judges can favour their own
    #   family: on the same Sonnet answers, a Haiku judge rated Sonnet vs Hydrogen 2-3.5
    #   points more favourably than the Hydrogen judge on both eval halves, and +7 vs
    #   -0.6 on faithfulness).
    #   Dec 2026 (ROADMAP #40): back to Gemini 4 Hydrogen @ low (JUDGE_THINKING_LEVEL),
    #   replacing Claude Haiku 5.5 when the writer moved to Claude. Coverage verdicts
    #   agreed with Haiku 91-96% (kappa 0.82-0.91); planted errors caught 28/30 (same as
    #   Haiku). Faithfulness reads ~99% (Haiku ~85%: it also flagged hedges written as
    #   firm statements). JUDGE_MODEL=claude-haiku-5-5 reverts (JUDGE_EFFORT applies then).
    JUDGE_MODEL: str = os.getenv("JUDGE_MODEL", "gemini-4-hydrogen")
    JUDGE_THINKING_LEVEL: str = os.getenv("JUDGE_THINKING_LEVEL", "low")
    # Effort for Claude judges (`--judge-model claude-*`): output_config.effort, one of
    # low|medium|high|xhigh|max. "" = the model's default (medium on Claude Haiku 5.5).
    # Pinned explicitly (a model-default change must not move the baseline); high
    # tested no better than medium. Used only when JUDGE_MODEL is a Claude model.
    JUDGE_EFFORT: str = os.getenv("JUDGE_EFFORT", "medium").strip().lower()
    # Gemini service tier for NON-streaming calls (eval runs: answer capture, judge). "" =
    # standard. "flex" = half price, but best-effort: each call can take minutes and may be
    # shed with 429/503 (Gemini Flex inference, preview). EVAL ONLY: never set it for the
    # API server. The chat streams its answers (streaming never sends a tier), but its
    # follow-up query rewrite and session titles use non-streaming calls and would stall.
    # Set it only on the command line of an eval script: GEMINI_SERVICE_TIER=flex python -m ...
    GEMINI_SERVICE_TIER: str = os.getenv("GEMINI_SERVICE_TIER", "").strip().lower()

    # Anthropic: the answer writer (Claude Sonnet), the retrieval query rewriter and
    # relevance check (chat path), and Claude judges. Never required at startup: without
    # a key the rewriter and relevance check are skipped and the answer is written by
    # LLM_FALLBACK_MODEL.
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

    # OpenAlex (corpus-expansion license checks only — scripts/find_open_copies.py).
    # Optional: without a key, calls share a small daily budget per IP address.
    OPENALEX_API_KEY: str = os.getenv("OPENALEX_API_KEY", "")

    # JWT verification (local ES256 via Supabase JWKS - replaces the per-request
    # network call to supabase.auth.get_user). Derived from SUPABASE_URL; the
    # rstrip guards against a trailing slash producing a mismatched `iss` (= 401).
    _SUPABASE_BASE: str = SUPABASE_URL.rstrip("/")
    SUPABASE_JWT_ISSUER: str = f"{_SUPABASE_BASE}/auth/v1" if _SUPABASE_BASE else ""
    SUPABASE_JWKS_URL: str = (
        f"{_SUPABASE_BASE}/auth/v1/.well-known/jwks.json" if _SUPABASE_BASE else ""
    )
    SUPABASE_JWT_AUD: str = "authenticated"
    SUPABASE_JWKS_TIMEOUT: float = float(os.getenv("SUPABASE_JWKS_TIMEOUT", "5.0"))
    JWT_LEEWAY: int = int(os.getenv("JWT_LEEWAY", "30"))  # seconds, clock-skew tolerance

    # RAG pipeline
    CHUNK_SIZE: int = int(os.getenv("CHUNK_SIZE", "800"))
    CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "200"))
    RAG_TOP_K: int = int(os.getenv("RAG_TOP_K", "5"))
    RAG_SIMILARITY_THRESHOLD: float = float(os.getenv("RAG_SIMILARITY_THRESHOLD", "0.3"))

    # Reranking (Phase 2 step 9' — cross-encoder rerank on a deep fetch).
    # Shipped config (Phase 2, final 2026-07-01): deep fetch (150, ef_search 500) ->
    # Voyage rerank-2.5 -> score-gated per-paper cap (base 2, normalized margin 0.15)
    # -> top-5. Validated airtight on 100 cases / two judges (custom Gemini + Ragas) from
    # one frozen-embedding pool: reranking beats vector (recall +0.15), and the score-gated
    # cap has the BEST recall of any config on BOTH judges while cutting single-paper
    # saturation 64%->38% at no overall-quality cost. FlashRank (ms-marco-MiniLM) was
    # measured first and DEGRADED retrieval; a HARD cap over-diversified single-paper
    # questions. See results/RERANK_EVAL_REPORT.md.
    # Dec 2026: model bumped rerank-2.5 -> rerank-3 (Voyage's drop-in successor,
    # same price; rerank-2.5 moved to legacy). The cap margin (0.15) was calibrated
    # on rerank-2.5 scores; it is range-normalized, so it should transfer, but
    # re-validate it on the next eval baseline. RERANK_MODEL=rerank-2.5 reverts.
    # Dec 2026 (eval v3): top-5 -> top-10 and per-paper cap 2 -> 3, shipped together with
    # SYSTEM_PROMPT rule 4 (per-part "research doesn't cover this"): more chunks alone made the
    # bot answer uncovered parts instead of flagging them. On 100 real questions the gold chunk
    # reaches the generator for 46% -> 58% of expected facts and the answer score rises
    # 50.3% -> 58.1% (+8.7 +/-2.5). Evidence: apps/api/results/EVAL_V3_REPORT.md.
    RERANK_ENABLED: bool = os.getenv("RERANK_ENABLED", "true").lower() == "true"
    RERANK_PROVIDER: str = os.getenv("RERANK_PROVIDER", "voyage")
    RERANK_MODEL: str = os.getenv("RERANK_MODEL", "rerank-3")
    RERANK_FETCH_DEPTH: int = int(os.getenv("RERANK_FETCH_DEPTH", "150"))
    # HNSW beam width for the deep fetch. 1000 on the half-precision index (migration 023):
    # 99.90% overlap with the exact top-150 on the v2 questions, p90 ~150 ms.
    # Capped at 1000, pgvector's maximum for hnsw.ef_search: a larger value would make
    # every match_chunks call error. It must also stay >= RERANK_FETCH_DEPTH, or the
    # index returns fewer candidates than requested.
    RERANK_EF_SEARCH: int = min(int(os.getenv("RERANK_EF_SEARCH", "1000")), 1000)
    # Per-paper cap base. Combined with the score gate below, a paper may exceed this cap
    # only when its extra chunk is clearly better than any new-paper alternative. 0 = no cap.
    RERANK_PER_PAPER_CAP: int = int(os.getenv("RERANK_PER_PAPER_CAP", "3"))
    # Score-gated cap margin. When > 0 (and cap > 0), a paper may exceed the cap if its
    # over-cap chunk outscores the best new-paper alternative by more than this margin
    # ("diversify only when nearly free"). 0 = plain hard cap. Within-query relative, so
    # the value depends on the reranker's score spread — 0.15 (of the score range) chosen
    # empirically as the peak of multi-vs-single-paper discrimination for Voyage rerank-2.5.
    RERANK_CAP_MARGIN: float = float(os.getenv("RERANK_CAP_MARGIN", "0.15"))
    # When true, RERANK_CAP_MARGIN is a FRACTION of the query's score range, not a raw
    # score gap (calibration-robust — reranker score spreads vary across queries).
    RERANK_CAP_NORMALIZE: bool = os.getenv("RERANK_CAP_NORMALIZE", "true").lower() == "true"
    RERANK_TOP_N: int = int(os.getenv("RERANK_TOP_N", "10"))
    # Max tokens a LOCAL cross-encoder reads per (query, chunk) pair (FlashRank only;
    # ignored by the Voyage API, which truncates server-side). FlashRank's default 128
    # truncates our ~800-token chunks; 512 is the MiniLM trained ceiling.
    RERANK_MAX_LENGTH: int = int(os.getenv("RERANK_MAX_LENGTH", "512"))
    # Similarity floor for the deep candidate fetch. 0.0 means "no floor" — it is
    # translated to -1.0 in retrieve_reranked() to dodge match_chunks' falsy-`or`
    # fallback to RAG_SIMILARITY_THRESHOLD. The floor must be off so the reranker
    # can see (and rescue) the low-vector-similarity-but-relevant tail.
    RERANK_FETCH_THRESHOLD: float = float(os.getenv("RERANK_FETCH_THRESHOLD", "0.0"))
    # Where FlashRank caches its downloaded ONNX model (first use fetches ~tens of MB).
    RERANK_CACHE_DIR: str = os.getenv("RERANK_CACHE_DIR", "")

    # Retrieval query rewrite (Dec 2026). Casual questions ("am I just accelerating
    # stalls?") read nothing like papers, so the reranker under-ranks chunks that are
    # already in the pool. An LLM rewrites the question into research terms; candidates
    # are fetched for both, RRF-fused, and reranked against BOTH. The final score is a
    # blend of per-query min-max-normalized scores: WEIGHT * question + (1 - WEIGHT) *
    # rewrite. Validated on 243 held-out chatbot-style questions (results/rewrite/v2):
    # nDCG@5 0.711 -> 0.742 (p=0.006), personal questions +0.040, direct questions
    # unchanged; 5-fold CV picked 0.7 in every fold. Reranking against the rewrite alone
    # HURT (-0.069), so the question must keep the larger weight.
    # Any rewrite failure (no key, timeout, API error) falls back to the question-only path.
    QUERY_REWRITE_ENABLED: bool = os.getenv("QUERY_REWRITE_ENABLED", "true").lower() == "true"
    QUERY_REWRITE_MODEL: str = os.getenv("QUERY_REWRITE_MODEL", "claude-haiku-5-5")
    QUERY_REWRITE_WEIGHT: float = float(os.getenv("QUERY_REWRITE_WEIGHT", "0.7"))
    # Measured rewrite latency: ~1.0s p50, ~2.1s p95. Past this, skip the rewrite.
    QUERY_REWRITE_TIMEOUT_S: float = float(os.getenv("QUERY_REWRITE_TIMEOUT_S", "4.0"))

    # LLM relevance check (src/core/relevance_check.py): after reranking, a fast model
    # grades the top RELEVANCE_CHECK_DEPTH candidates per ask of the question (1-3 + quoted
    # sentence) and the generator's passages are chosen by those grades, then filled from
    # the reranker's order. Eval v3 offline (scripts/selection_trial.py), gold hit@10 vs
    # the reranker alone: +5.8 +/-2.2 (plain top-30 candidates, tuning half A), +12.4
    # +/-3.2 on held-out half B (mixed candidates). Thinking off: ~3.5s median, ~26k tokens.
    # Any failure keeps the reranker's own selection.
    RELEVANCE_CHECK_ENABLED: bool = os.getenv("RELEVANCE_CHECK_ENABLED", "true").lower() == "true"
    RELEVANCE_CHECK_MODEL: str = os.getenv("RELEVANCE_CHECK_MODEL", "claude-haiku-5-5")
    RELEVANCE_CHECK_DEPTH: int = int(os.getenv("RELEVANCE_CHECK_DEPTH", "30"))
    # Measured (concurrency 6): p50 3.5s, p90 5.2s, max 6.8s over 50 questions.
    RELEVANCE_CHECK_TIMEOUT_S: float = float(os.getenv("RELEVANCE_CHECK_TIMEOUT_S", "10.0"))
    # The ask split runs concurrently with the rewrite + fetch; it never waits past this.
    RELEVANCE_ASKS_TIMEOUT_S: float = float(os.getenv("RELEVANCE_ASKS_TIMEOUT_S", "4.0"))

    # Message gate (src/core/message_gate.py), chat only: a fast model sorts each message
    # into research / small talk / off topic and writes the short reply for the last two,
    # which then skip retrieval and the writer. Runs concurrently with retrieval, so its
    # latency is hidden for research questions; any failure or timeout means research.
    MESSAGE_GATE_ENABLED: bool = os.getenv("MESSAGE_GATE_ENABLED", "true").lower() == "true"
    MESSAGE_GATE_MODEL: str = os.getenv("MESSAGE_GATE_MODEL", "claude-haiku-5-5")
    MESSAGE_GATE_TIMEOUT_S: float = float(os.getenv("MESSAGE_GATE_TIMEOUT_S", "4.0"))

    @classmethod
    def validate(cls) -> None:
        if not cls.SUPABASE_URL:
            raise ValueError("SUPABASE_URL not configured")
        if not cls.SUPABASE_SECRET_KEY:
            raise ValueError("SUPABASE_SECRET_KEY not configured")


config = Config()
