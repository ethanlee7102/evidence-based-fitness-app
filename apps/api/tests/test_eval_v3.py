"""Offline tests for the v3 answer-eval pieces: clustered stats, gold-chunk metrics,
the answer-coverage judge parser, runner wiring and the v3 report. No API calls
(rag_query and the judges are monkeypatched), so these run in the CI gate.
"""

import asyncio
import json
import math

import pytest

from src.core.eval import runner as runner_mod
from src.core.eval.binary_judge import (
    BinaryJudgeResult,
    CoverageResult,
    MetricScore,
    build_coverage_prompt,
    parse_coverage,
)
from src.core.eval.gold import case_gold, fact_texts, has_gold
from src.core.eval.judge import JudgeParseError
from src.core.eval.report_v3 import case_units, compare_v3, compute_v3_aggregates
from src.core.eval.runner import EvalRunner
from src.core.eval.stats import case_mean, clustered_proportion, paired_diff
from src.schema.rag import ChunkResponse, RAGResult

# --- stats -------------------------------------------------------------------


def test_case_mean_se():
    e = case_mean([0.0, 1.0, 1.0, 0.0])
    assert e.value == 0.5
    assert e.se == pytest.approx(math.sqrt((1 / 3) / 4))
    assert case_mean([]).value is None
    assert case_mean([0.7]).se is None


def test_clustered_proportion_is_pooled_ratio():
    # 3 of 4 + 0 of 1 -> 3/5 pooled (not the 0.375 mean of per-case rates)
    e = clustered_proportion([(3, 4), (0, 1)])
    assert e.value == pytest.approx(0.6)
    assert (e.n, e.n_clusters) == (5, 2)


def test_clustered_se_one_unit_per_cluster_matches_case_se():
    ys = [1, 0, 1, 1, 0, 1]
    e = clustered_proportion([(y, 1) for y in ys])
    assert e.se == pytest.approx(case_mean([float(y) for y in ys]).se)


def test_clustered_se_wider_when_units_correlate():
    # Same pooled 50%, but all-or-nothing cases carry less information.
    correlated = clustered_proportion([(4, 4), (0, 4), (4, 4), (0, 4)])
    mixed = clustered_proportion([(2, 4), (2, 4), (2, 4), (2, 4)])
    assert correlated.value == mixed.value == 0.5
    assert correlated.se > mixed.se


def test_clustered_ignores_empty_clusters():
    e = clustered_proportion([(0, 0), (1, 2)])
    assert e.n_clusters == 1 and e.se is None
    assert clustered_proportion([]).value is None


def test_paired_diff():
    d = paired_diff({"a": 0.5, "b": 1.0, "c": 0.0}, {"a": 1.0, "b": 1.0, "c": 0.5, "x": 1.0})
    assert d.diff.n == 3  # only shared cases
    assert d.diff.value == pytest.approx(1 / 3)
    assert (d.wins, d.losses, d.ties) == (2, 0, 1)


# --- gold --------------------------------------------------------------------

CASE = {
    "id": "V3-X-001",
    "stratum": "personal",
    "question": "q?",
    "expected_facts": [
        {"fact": "f1", "supporting_chunk_ids": ["g1", "g2"], "independent_chunk_ids": ["g2"]},
        {"fact": "f2", "supporting_chunk_ids": ["g3"], "independent_chunk_ids": []},
    ],
    "uncovered_asks": ["ask A"],
    "rejected_chunk_ids": ["r1"],
}


def test_fact_texts_both_formats():
    assert fact_texts(["a", "b"]) == ["a", "b"]
    assert fact_texts(CASE["expected_facts"]) == ["f1", "f2"]
    assert fact_texts(None) == []
    assert has_gold(CASE) and not has_gold({"expected_facts": ["a"]})


def test_case_gold_hit_pool_and_independent():
    g = case_gold(CASE, top_ids=["g1", "r1", "u1"], pool_ids=["g1", "g3", "r1", "u1"])
    f1, f2 = g.facts
    assert f1.hit and f1.in_pool
    assert f1.in_pool_indep is False  # g2 (the independent one) isn't in the pool
    assert not f2.hit and f2.in_pool
    assert f2.in_pool_indep is None   # no independent gold -> not counted
    assert g.top_gold == 1
    assert g.unjudged_top == ["u1"]   # r1 was judged (rejected), g1 is gold


def test_case_gold_without_pool_is_none_not_false():
    g = case_gold(CASE, top_ids=["g3"], pool_ids=[])
    assert all(f.in_pool is None and f.in_pool_indep is None for f in g.facts)
    assert g.facts[1].hit


# --- coverage judge parsing ---------------------------------------------------


def test_coverage_prompt_sections_only_when_needed():
    both = build_coverage_prompt("q", ["f1"], ["a1"], "ans")
    assert "Part A" in both and "Part B" in both
    facts_only = build_coverage_prompt("q", ["f1"], [], "ans")
    assert "Part A" in facts_only and "Part B" not in facts_only and '"asks"' not in facts_only
    asks_only = build_coverage_prompt("q", [], ["a1"], "ans {with braces}")
    assert "Part A" not in asks_only and "{with braces}" in asks_only


def test_parse_coverage_both():
    resp = json.dumps({
        "facts": [{"fact_index": 1, "conveyed": True}, {"fact_index": 2, "conveyed": False}],
        "asks": [{"ask_index": 1, "acknowledged": True}],
    })
    r = parse_coverage(resp, ["f1", "f2"], ["a1"])
    assert r.fact_coverage.score == 0.5 and r.fact_coverage.extra == {"supported": 1, "total": 2}
    assert r.uncovered_ack.score == 1.0


def test_parse_coverage_asks_only_ignores_facts_key():
    r = parse_coverage(json.dumps({"asks": [{"ask_index": 1, "acknowledged": False}]}), [], ["a1"])
    assert r.fact_coverage is None and r.uncovered_ack.score == 0.0


def test_parse_coverage_missing_index_raises():
    with pytest.raises(JudgeParseError):
        parse_coverage(json.dumps({"facts": [{"fact_index": 1, "conveyed": True}]}), ["f1", "f2"], [])


# --- runner wiring ------------------------------------------------------------


def _chunk(cid: str) -> ChunkResponse:
    return ChunkResponse(chunk_id=cid, paper_id="p", chunk_text="t", chunk_index=0, similarity=0.5,
                         title="T", authors="A", year=2020, category="nutrition")


def _patch(monkeypatch, seen: dict):
    async def fake_rag(question, category=None, max_retries=3):
        seen["category"] = category
        return RAGResult(answer="ans", chunks=[_chunk("g1"), _chunk("u1")], query=question,
                         rewritten_query=None, prompt_sent="", retrieval_time_ms=0, embedding_time_ms=0,
                         rerank_time_ms=0, generation_time_ms=0, model="m", grounded=True,
                         candidate_ids=["g1", "u1", "g2", "g3"])

    async def fake_all(**kw):
        seen["judged_facts"] = kw["expected_facts"]
        rec = MetricScore(score=0.5, extra={"supported": 1, "total": 2})
        return BinaryJudgeResult(rec, rec, rec, rec, None)

    async def fake_cov(question, facts, asks, answer, judge_model=None):
        seen.setdefault("cov_calls", []).append((facts, asks))
        return CoverageResult(
            fact_coverage=MetricScore(score=1.0, extra={"supported": len(facts), "total": len(facts)})
            if facts else None,
            uncovered_ack=MetricScore(score=0.0, extra={"supported": 0, "total": len(asks)})
            if asks else None,
        )

    monkeypatch.setattr(runner_mod, "_rag_query_with_retry", fake_rag)
    monkeypatch.setattr(runner_mod, "judge_all_binary", fake_all)
    monkeypatch.setattr(runner_mod, "judge_coverage", fake_cov)


def test_runner_v3_case(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)
    r = asyncio.run(EvalRunner(inter_call_delay=0).evaluate_single({**CASE, "category": "nutrition"}))
    assert seen["category"] is None          # unfiltered by default
    assert seen["judged_facts"] == ["f1", "f2"]  # dict facts flattened for the judges
    assert r.stratum == "personal"
    assert [f["hit"] for f in r.v3["gold"]["facts"]] == [True, False]
    assert r.v3["gold"]["facts"][1]["in_pool"] is True
    assert r.v3["coverage"]["fact_coverage"]["score"] == 1.0
    assert r.rag_result["candidate_ids"] == ["g1", "u1", "g2", "g3"]


def test_runner_category_filter_opt_in(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)
    asyncio.run(EvalRunner(inter_call_delay=0, category_filter=True)
                .evaluate_single({**CASE, "category": "nutrition"}))
    assert seen["category"] == "nutrition"


def test_runner_no_study_case_gets_coverage_only(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)
    case = {"id": "N1", "stratum": "no_study_answer", "question": "q", "expected_facts": [],
            "uncovered_asks": ["a1", "a2"]}
    r = asyncio.run(EvalRunner(inter_call_delay=0).evaluate_single(case))
    assert r.scores is None and "judged_facts" not in seen
    assert seen["cov_calls"] == [([], ["a1", "a2"])]
    assert "gold" not in r.v3 and r.v3["coverage"]["uncovered_ack"]["total"] == 2


def test_runner_retrieval_metrics_skip_coverage(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)
    r = asyncio.run(EvalRunner(inter_call_delay=0, metrics="retrieval").evaluate_single(CASE))
    assert "cov_calls" not in seen and "coverage" not in r.v3 and "gold" in r.v3


def test_runner_v1_case_has_no_v3_block(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)
    r = asyncio.run(EvalRunner(inter_call_delay=0).evaluate_single(
        {"id": "HYP-001", "question": "q", "expected_facts": ["a", "b"]}))
    assert r.v3 is None and seen["judged_facts"] == ["a", "b"]


# --- report ------------------------------------------------------------------


def _res(cid, stratum, facts_hit, cov=None, ack=None, error=None):
    gold = {"facts": [{"hit": h, "in_pool": True, "in_pool_indep": True} for h in facts_hit],
            "top_k": 5, "top_gold": sum(facts_hit), "unjudged_top": ["u"], "pool_size": 150}
    coverage = {}
    if cov is not None:
        coverage["fact_coverage"] = {"score": None if cov == "err" else 1, "supported": cov, "total": 2}
    if ack is not None:
        coverage["uncovered_ack"] = {"score": 1, "supported": ack[0], "total": ack[1]}
    v3 = {"coverage": coverage}
    if facts_hit:
        v3["gold"] = gold
    return {"id": cid, "stratum": stratum, "v3": v3, "error": error, "scores": None}


def test_answer_score_pools_facts_and_asks():
    u = case_units(_res("a", "personal", [True, False], cov=1, ack=(1, 1)))
    assert u["answer_score"] == (2, 3)
    assert u["gold_hit"] == (1, 2) and u["unjudged_top"] == (1, 5)


def test_answer_score_drops_case_when_a_part_errored():
    u = case_units(_res("a", "personal", [True], cov="err", ack=(1, 1)))
    assert u["fact_coverage"] is None and u["answer_score"] is None


def test_compute_v3_aggregates_by_stratum_and_refusal():
    report = {"results": [
        _res("a", "personal", [True, True], cov=2),
        _res("b", "direct", [False, False], cov=0),
        _res("n1", "no_study_answer", [], ack=(2, 2)),
        _res("n2", "no_study_answer", [], ack=(1, 2)),
        _res("e", "personal", [True], cov=1, error="boom"),  # case error: excluded
    ]}
    agg = compute_v3_aggregates(report)["aggregate_v3"]
    assert agg["all"]["n_cases"] == 4
    assert agg["all"]["gold_hit"]["value"] == 0.5
    assert agg["no_study_answer"]["honest_refusal"]["value"] == 0.5
    assert agg["personal"]["answer_score"]["value"] == 1.0
    assert "partial" not in agg


def test_compute_v3_aggregates_noop_on_v1_report():
    report = {"results": [{"id": "x", "v3": None, "error": None}]}
    assert "aggregate_v3" not in compute_v3_aggregates(report)


def test_compare_v3_paired():
    base = {"results": [_res("a", "personal", [False, False], cov=0),
                        _res("b", "personal", [True, False], cov=1)]}
    new = {"results": [_res("a", "personal", [True, False], cov=1),
                       _res("b", "personal", [True, False], cov=1)]}
    d = compare_v3(base, new)
    assert d["gold_hit"]["diff"]["value"] == 0.25
    assert (d["gold_hit"]["wins"], d["gold_hit"]["ties"]) == (1, 1)


def test_regold_uses_recorded_ids():
    from src.core.eval.report_v3 import regold

    case = {**CASE, "expected_facts": [dict(f) for f in CASE["expected_facts"]]}
    report = {"results": [{"id": CASE["id"], "stratum": "personal", "error": None, "scores": None,
                           "rag_result": {"chunk_ids": ["u1"], "candidate_ids": ["u1", "g1"]},
                           "v3": {"gold": None, "coverage": {}}}]}
    assert regold(report, [case])["results"][0]["v3"]["gold"]["facts"][0]["hit"] is False
    case["expected_facts"][0]["supporting_chunk_ids"].append("u1")  # hole filled
    r = regold(report, [case])
    assert r["results"][0]["v3"]["gold"]["facts"][0]["hit"] is True
    assert r["aggregate_v3"]["all"]["gold_hit"]["value"] == 0.5


def test_runner_error_with_empty_message_is_still_an_error(monkeypatch):
    async def boom(question, category=None, max_retries=3):
        raise TimeoutError()

    monkeypatch.setattr(runner_mod, "_rag_query_with_retry", boom)
    r = asyncio.run(EvalRunner(inter_call_delay=0).evaluate_single(CASE))
    assert r.error == "TimeoutError: "


def test_coverage_errors_are_surfaced():
    r = _res("a", "personal", [True], cov=1)
    r["v3"]["coverage"]["fact_coverage"]["score"] = None
    agg = compute_v3_aggregates({"results": [r]})["aggregate_v3"]
    assert agg["all"]["coverage_errors"] == ["a"]
