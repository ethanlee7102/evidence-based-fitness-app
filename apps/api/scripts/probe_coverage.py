"""Corpus coverage probe — how well does the corpus answer a list of questions? NO LLM.

Runs each question through the production retrieval path (deep fetch -> Voyage rerank ->
score-gated per-paper cap -> top-5) and records the reranker's relevance scores plus which
papers surfaced. The reranker score is a topic-match signal, not proof the answer is in the
chunk, so scores are interpreted against a CALIBRATION run over the existing eval dataset
(questions the corpus is known to answer): a probe question scoring well below that
distribution is a likely coverage gap.

Cost: Voyage only (1 query embedding + 1 rerank over ~150 chunks per question).

Usage:
    # calibration: the existing eval questions (known-covered reference distribution)
    python -m scripts.probe_coverage --eval-dataset --output results/coverage/calibration.json
    # the gap probe
    python -m scripts.probe_coverage --questions tests/eval/coverage_probe.json \
        --output results/coverage/probe_before.json
"""

import argparse
import asyncio
import json
import statistics
from datetime import datetime
from pathlib import Path

from src.core.retrieval import retrieve_reranked
from src.utils.config import config

EVAL_DATASET = Path("tests/eval/test_dataset.json")
SNIPPET_CHARS = 220


def _load_eval_questions() -> list[dict]:
    ds = json.loads(EVAL_DATASET.read_text())
    cases = ds["test_cases"] if isinstance(ds, dict) and "test_cases" in ds else ds
    return [
        {"id": c["id"], "category": c.get("category"), "area": "eval", "question": c["question"]}
        for c in cases
    ]


async def _probe_one(q: dict, sem: asyncio.Semaphore, query_rewrite: bool = False) -> dict:
    async with sem:
        for attempt in range(3):
            try:
                result = await retrieve_reranked(q["question"], query_rewrite=query_rewrite)
                break
            except Exception as e:  # transient Voyage/Supabase errors: back off and retry
                if attempt == 2:
                    return {**q, "error": str(e)}
                await asyncio.sleep(2 ** (attempt + 1))
    chunks = result.chunks
    scores = [c.rerank_score or 0.0 for c in chunks]
    papers = list(dict.fromkeys(f"{c.authors} {c.year}" for c in chunks))
    return {
        **q,
        "top1": round(scores[0], 4) if scores else 0.0,
        "top3_mean": round(statistics.mean(scores[:3]), 4) if scores else 0.0,
        "top5_mean": round(statistics.mean(scores), 4) if scores else 0.0,
        "n_papers": len(papers),
        "chunks": [
            {
                "chunk_id": c.chunk_id,
                "paper": f"{c.authors} {c.year}",
                "title": c.title,
                "category": c.category,
                "section": c.section,
                "rerank": round(c.rerank_score or 0.0, 4),
                "snippet": c.chunk_text[:SNIPPET_CHARS].replace("\n", " "),
            }
            for c in chunks
        ],
    }


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--questions", type=Path, help="JSON list of {id, category, area, question}")
    src.add_argument("--eval-dataset", action="store_true", help="probe the existing eval questions")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--ids", nargs="*", help="only these question ids")
    ap.add_argument("--set", dest="qset", help="only questions whose 'set' field equals this")
    # Off by default: gap detection reads the ABSOLUTE question-vs-chunk rerank score, and
    # with the rewrite on, rerank_score is a normalized 0-1 blend on a different scale.
    ap.add_argument("--query-rewrite", action="store_true",
                    help="use the LLM retrieval rewrite (billed; changes the rerank_score scale)")
    args = ap.parse_args()

    questions = _load_eval_questions() if args.eval_dataset else json.loads(args.questions.read_text())
    if args.ids:
        wanted = set(args.ids)
        questions = [q for q in questions if q["id"] in wanted]
    if args.qset:
        questions = [q for q in questions if q.get("set") == args.qset]
    if not questions:
        raise SystemExit("no questions matched the filters")

    sem = asyncio.Semaphore(args.concurrency)
    results = await asyncio.gather(*(_probe_one(q, sem, args.query_rewrite) for q in questions))

    ok = [r for r in results if "error" not in r]
    errors = [r for r in results if "error" in r]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({
        "metadata": {
            "created": datetime.now().isoformat(timespec="seconds"),
            "source": "eval_dataset" if args.eval_dataset else str(args.questions),
            "n": len(results),
            "errors": len(errors),
            "rerank_model": config.RERANK_MODEL,
            "embedding_model": config.EMBEDDING_MODEL,
            "fetch_depth": config.RERANK_FETCH_DEPTH,
            "query_rewrite": args.query_rewrite,
        },
        "results": results,
    }, indent=2))

    top1 = sorted(r["top1"] for r in ok)
    if top1:
        q = statistics.quantiles(top1, n=10) if len(top1) >= 10 else top1
        print(f"probed {len(ok)} ({len(errors)} errors) -> {args.output}")
        print(f"top1 rerank: min {top1[0]:.3f}  p10 {q[0]:.3f}  median {statistics.median(top1):.3f}  max {top1[-1]:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
