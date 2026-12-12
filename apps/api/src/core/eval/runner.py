"""Eval runner — orchestrates RAG query + binary judge scoring for a test dataset.

Processes test cases sequentially with rate limiting to stay within
Gemini rate limits (free tier: 20 RPD; paid tier: 2000 RPD).

Uses the binary/decomposed judge (`binary_judge.py`): four LLM calls per scored
case (recall, relevancy+precision shared, faithfulness, answer-relevancy gate),
each a proportion in [0, 1] computed from binary atoms — or `None` when errored.

v3 cases (expected facts with gold chunk ids, `uncovered_asks`) also get a `v3`
block: deterministic gold-chunk metrics (`gold.py`: hit@k, in-pool) and one more
judge call for answer coverage (facts conveyed, uncovered asks acknowledged). That
call also runs for no-fact cases, where acknowledging the gap IS the expected answer.
"""

import asyncio
import logging
import time
from dataclasses import dataclass

from src.core.eval.binary_judge import (
    SCORED_METRICS,
    BinaryJudgeResult,
    judge_all_binary,
    judge_coverage,
)
from src.core.eval.gold import case_gold, fact_texts, has_gold
from src.schema.rag import ChunkResponse, RAGResult
from src.utils.config import config

logger = logging.getLogger(__name__)


@dataclass
class EvalTestResult:
    """Result from evaluating a single test case."""

    id: str
    question: str
    category: str | None
    difficulty: str
    tags: list[str]
    scores: dict | None = None  # BinaryJudgeResult.to_dict()
    overall_score: float | None = None
    rag_result: dict | None = None
    error: str | None = None
    stratum: str | None = None
    v3: dict | None = None  # {"gold": CaseGold dict, "coverage": CoverageResult dict}


async def _rag_query_with_retry(
    question: str,
    category: str | None = None,
    max_retries: int = 3,
) -> RAGResult:
    """Wrap rag_query with retry logic for 429/503/529 errors (529 = Anthropic overloaded).

    The writer fallback is off: an eval run must not silently mix answer writers."""
    # Imported lazily so that importing the eval package (e.g. the offline judge
    # unit tests) doesn't pull in the full RAG pipeline -> retrieval -> supabase
    # chain, which isn't installed in the lean CI environment.
    from src.core.rag_pipeline import rag_query

    delays = [2.0, 5.0, 10.0]

    for attempt in range(max_retries):
        try:
            return await rag_query(query=question, category=category, writer_fallback=False)
        except RuntimeError as e:
            err = str(e)
            if any(code in err for code in ("429", "503", "529")) and attempt < max_retries - 1:
                delay = delays[attempt]
                logger.warning(
                    f"RAG query retryable error (attempt {attempt + 1}/{max_retries}), "
                    f"retrying in {delay}s..."
                )
                await asyncio.sleep(delay)
            else:
                raise

    raise RuntimeError("Max retries exceeded for rag_query")


def _rag_result_from_fixture(entry: dict, query: str) -> RAGResult:
    """Rebuild a RAGResult from a frozen fixture entry (no live rag_query).

    Lets the custom judge score the exact same RAG outputs as the Ragas
    runner. `prompt_sent` / `embedding_time_ms` aren't persisted in the
    fixture and aren't needed for judging, so they're zeroed.
    """
    chunks = [ChunkResponse(**c) for c in entry.get("chunks", [])]
    return RAGResult(
        answer=entry.get("answer", ""),
        chunks=chunks,
        query=query,
        rewritten_query=entry.get("rewritten_query"),
        prompt_sent="",
        retrieval_time_ms=entry.get("retrieval_time_ms", 0.0),
        embedding_time_ms=0.0,
        rerank_time_ms=entry.get("rerank_time_ms", 0.0),
        generation_time_ms=entry.get("generation_time_ms", 0.0),
        model=entry.get("model", config.LLM_MODEL),
        grounded=entry.get("grounded", len(chunks) > 0),
        retrieval_rewrite=entry.get("retrieval_rewrite"),
        # Older fixtures recorded no pool: in-pool metrics are then n/a, not 0.
        candidate_ids=entry.get("candidate_ids") or [],
        retrieval_asks=entry.get("retrieval_asks"),
        relevance_applied=entry.get("relevance_applied", False),
        relevance_time_ms=entry.get("relevance_time_ms", 0.0),
    )


def _rag_result_to_dict(result: RAGResult) -> dict:
    """Extract serializable metadata from RAGResult."""
    return {
        "answer": result.answer,
        "grounded": result.grounded,
        "chunks_retrieved": len(result.chunks),
        "papers": list(
            {f"{c.authors}, {c.year}" for c in result.chunks}
        ),
        "retrieval_time_ms": round(result.retrieval_time_ms, 1),
        "generation_time_ms": round(result.generation_time_ms, 1),
        "model": result.model,
        "rewritten_query": result.rewritten_query,
        "retrieval_rewrite": result.retrieval_rewrite,
        "chunk_ids": [c.chunk_id for c in result.chunks],
        "candidate_ids": result.candidate_ids,
        "retrieval_asks": result.retrieval_asks,
        "relevance_applied": result.relevance_applied,
        "relevance_time_ms": round(result.relevance_time_ms, 1),
    }


# Which scored metrics contribute to `overall` per --metrics filter. The gate
# (answer_relevancy) has no numeric score and never contributes.
_RETRIEVAL_METRICS = (
    "contextual_relevancy",
    "contextual_recall",
    "contextual_precision",
)
_GENERATION_METRICS = ("faithfulness",)


def _compute_overall(scores_dict: dict, metrics_filter: str | None) -> float | None:
    """Mean of the scored metric proportions selected by the filter.

    Excludes errored metrics (score=None) and the gate (no `score` key). Returns
    None when nothing in the selection scored (e.g. every metric errored).
    """
    if metrics_filter == "retrieval":
        keys: tuple[str, ...] = _RETRIEVAL_METRICS
    elif metrics_filter == "generation":
        keys = _GENERATION_METRICS
    else:
        keys = SCORED_METRICS
    vals = [
        scores_dict[k]["score"]
        for k in keys
        if k in scores_dict and scores_dict[k].get("score") is not None
    ]
    return round(sum(vals) / len(vals), 4) if vals else None


class EvalRunner:
    """Runs RAG evaluation against a test dataset."""

    def __init__(
        self,
        min_delay: float = 7.0,
        verbose: bool = False,
        inter_call_delay: float = 5.0,
        judge_model: str | None = None,
        metrics: str | None = None,
        fixture_map: dict | None = None,
        concurrency: int = 1,
        category_filter: bool = False,
    ):
        self.min_delay = min_delay
        self.verbose = verbose
        self.judge_model = judge_model
        self.metrics = metrics  # "retrieval", "generation", or None (all)
        # {case_id: fixture_entry} — when set, judge frozen RAG outputs
        # instead of calling rag_query live.
        self.fixture_map = fixture_map
        # Max cases judged concurrently. Bounded by a semaphore in run(); the
        # 429/5xx exponential-backoff retry in judge._generate_with_retry is the
        # rate-limit safety net. concurrency=1 preserves the old sequential path.
        self.concurrency = max(1, concurrency)
        # The per-call pacing was a free-tier RPM workaround; under bounded
        # concurrency it is redundant, so drop it when running concurrently.
        self.inter_call_delay = 0.0 if self.concurrency > 1 else inter_call_delay
        # Restrict retrieval to the case's category. Off by default: the chat sends a
        # category only when the user picks one, and v3 gold often sits in another
        # category than the case's label (159 of 377 facts), so a filter would hide it.
        self.category_filter = category_filter

    def _v3_block(self, test_case: dict, rag_result: RAGResult) -> dict | None:
        """Deterministic gold metrics for a v3 case (None for a v1 case)."""
        if not (has_gold(test_case) or "uncovered_asks" in test_case):
            return None
        block: dict = {}
        if has_gold(test_case):
            block["gold"] = case_gold(
                test_case,
                top_ids=[c.chunk_id for c in rag_result.chunks],
                pool_ids=rag_result.candidate_ids,
            ).to_dict()
        return block

    async def _add_coverage(self, block: dict | None, test_case: dict, rag_result: RAGResult) -> None:
        """Answer-coverage judge call (generation group) into the v3 block."""
        if block is None or self.metrics == "retrieval":
            return
        coverage = await judge_coverage(
            question=test_case["question"],
            facts=fact_texts(test_case.get("expected_facts")),
            asks=test_case.get("uncovered_asks") or [],
            answer=rag_result.answer,
            judge_model=self.judge_model,
        )
        if coverage is not None:
            block["coverage"] = coverage.to_dict()

    async def evaluate_single(self, test_case: dict) -> EvalTestResult:
        """Evaluate a single test case: RAG query + judge scoring."""
        case_id = test_case["id"]
        question = test_case["question"]
        category = test_case.get("category")
        expected_facts = fact_texts(test_case.get("expected_facts"))
        stratum = test_case.get("stratum")
        difficulty = test_case.get("difficulty") or "unknown"
        tags = test_case.get("tags", [])
        # A case is out-of-scope when tagged OR carrying zero expected_facts (same
        # definition as deterministic_checks.check_refusal). The 0-fact clause also
        # guards the binary recall judge, which cannot score supported/total over an
        # empty fact set — such a case is skipped here (grounded-flag check only).
        is_oos = "out-of-scope" in tags or not expected_facts

        if self.verbose:
            print(f"  [{case_id}] {question[:60]}...")

        try:
            # 1. Get RAG outputs — frozen fixture if provided, else live query
            fixture_entry = self.fixture_map.get(case_id) if self.fixture_map else None
            if fixture_entry is not None:
                rag_result = _rag_result_from_fixture(fixture_entry, query=question)
            else:
                rag_result = await _rag_query_with_retry(
                    question, category if self.category_filter else None
                )
            rag_dict = _rag_result_to_dict(rag_result)
            v3 = self._v3_block(test_case, rag_result)

            # For out-of-scope questions, just check grounded flag
            if is_oos:
                await self._add_coverage(v3, test_case, rag_result)
                if self.verbose:
                    grounded = rag_result.grounded
                    print(f"         OOS → grounded={grounded}")
                return EvalTestResult(
                    id=case_id,
                    question=question,
                    category=category,
                    difficulty=difficulty,
                    tags=tags,
                    scores=None,
                    overall_score=None,
                    rag_result=rag_dict,
                    error=None,
                    stratum=stratum,
                    v3=v3,
                )

            # 2. Run binary judge scoring (up to 4 calls: recall,
            #    relevancy+precision, faithfulness, answer-relevancy gate; a
            #    --metrics group runs only its 2)
            judge_result: BinaryJudgeResult = await judge_all_binary(
                question=question,
                expected_facts=expected_facts,
                chunks=rag_result.chunks,
                answer=rag_result.answer,
                inter_call_delay=self.inter_call_delay,
                judge_model=self.judge_model,
                metrics=self.metrics,
            )

            await self._add_coverage(v3, test_case, rag_result)
            scores_dict = judge_result.to_dict()
            overall = _compute_overall(scores_dict, self.metrics)

            if self.verbose:
                shown = f"{overall:.3f}" if overall is not None else "n/a (all errored)"
                print(f"         Overall: {shown}")

            return EvalTestResult(
                id=case_id,
                question=question,
                category=category,
                difficulty=difficulty,
                tags=tags,
                scores=scores_dict,
                overall_score=overall,
                rag_result=rag_dict,
                error=None,
                stratum=stratum,
                v3=v3,
            )

        except Exception as e:
            # Some exceptions (e.g. network timeouts) have an empty message; an empty
            # error string would read as "no error" downstream, so always name the type.
            e = RuntimeError(f"{type(e).__name__}: {e}")
            logger.error(f"[{case_id}] Error: {e}")
            if self.verbose:
                print(f"         ERROR: {e}")
            return EvalTestResult(
                id=case_id,
                question=question,
                category=category,
                difficulty=difficulty,
                tags=tags,
                error=str(e),
                stratum=stratum,
            )

    async def _run_sequential(self, dataset: list[dict]) -> list[EvalTestResult]:
        """One case at a time with an inter-case delay (free-tier-safe pacing)."""
        results: list[EvalTestResult] = []
        for i, test_case in enumerate(dataset):
            results.append(await self.evaluate_single(test_case))
            if i < len(dataset) - 1:
                await asyncio.sleep(self.min_delay)
        return results

    async def _run_concurrent(self, dataset: list[dict]) -> list[EvalTestResult]:
        """Judge up to `concurrency` cases at once, bounded by a semaphore.

        gather preserves input order, so results align with `dataset`. Rate
        limits are handled by the per-call 429/5xx backoff, not by pacing.
        """
        sem = asyncio.Semaphore(self.concurrency)

        async def _bounded(test_case: dict) -> EvalTestResult:
            async with sem:
                return await self.evaluate_single(test_case)

        return list(await asyncio.gather(*(_bounded(tc) for tc in dataset)))

    async def run(self, dataset: list[dict]) -> dict:
        """Run evaluation on the full dataset. Returns report dict."""
        start_time = time.time()
        mode = "binary"

        print(
            f"\nStarting RAG evaluation ({len(dataset)} cases, mode={mode}, "
            f"concurrency={self.concurrency})...\n"
        )

        if self.concurrency > 1:
            results = await self._run_concurrent(dataset)
        else:
            results = await self._run_sequential(dataset)

        duration_s = time.time() - start_time

        # Build report
        report = {
            "metadata": {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "model": config.LLM_MODEL,
                "thinking_level": config.LLM_THINKING_LEVEL,
                "judge_model": self.judge_model or config.JUDGE_MODEL,
                # Recorded so a score change is attributable: a judge model OR
                # judge thinking-level change means a new baseline, not a regression.
                "judge_thinking_level": (
                    None
                    if (self.judge_model or config.JUDGE_MODEL).startswith("claude-")
                    else config.JUDGE_THINKING_LEVEL
                ),
                "judge_effort": (
                    (config.JUDGE_EFFORT or "model default")
                    if (self.judge_model or config.JUDGE_MODEL).startswith("claude-")
                    else None
                ),
                "rerank_model": config.RERANK_MODEL if config.RERANK_ENABLED else None,
                "top_k": config.RAG_TOP_K,
                "similarity_threshold": config.RAG_SIMILARITY_THRESHOLD,
                "duration_s": round(duration_s, 1),
                "judge_mode": mode,
                "total_cases": len(dataset),
                "failed_cases": sum(1 for r in results if r.error),
                "metrics_filter": self.metrics,
                "concurrency": self.concurrency,
                "from_fixture": self.fixture_map is not None,
                "category_filter": self.category_filter,
                "gemini_service_tier": config.GEMINI_SERVICE_TIER or "standard",
            },
            "results": [
                {
                    "id": r.id,
                    "question": r.question,
                    "category": r.category,
                    "stratum": r.stratum,
                    "difficulty": r.difficulty,
                    "tags": r.tags,
                    "scores": r.scores,
                    "overall_score": r.overall_score,
                    "rag_result": r.rag_result,
                    "error": r.error,
                    "v3": r.v3,
                }
                for r in results
            ],
        }

        return report
