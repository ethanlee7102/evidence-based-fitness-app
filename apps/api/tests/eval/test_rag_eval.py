"""Threshold-based pytest assertions for the eval v3 answer eval.

Run with: pytest tests/eval/ -m eval -v

Scores the canonical frozen fixture (`src/core/eval/fixtures.py`: the shipped config on
the 100-question v3 set) with the pinned judge (Claude Haiku 5.5 @ medium, structured
outputs; lean judge = answer coverage + faithfulness + answer-relevancy gate). Gold-chunk
metrics are deterministic. Eval-marked (live judge calls, ~$0.25 of Anthropic credits)
and excluded from CI: a regression tripwire run on demand.
"""

import pytest

# Set ~0.10 below the v3 baseline of the shipped config under the pinned judge
# (results/run_v3_production_haiku.json, 2026-12-07):
#   answer 0.503 / facts 0.488 / uncovered asks 0.537 / honest refusal 0.583 (7/12) /
#   gold hit 0.464 / faithfulness 0.854 / gate 1.0.
# Faithfulness under Haiku counts over-claiming (answer more certain than its source), so
# its absolute level is lower than the old Hydrogen judge's; compare it between configs.
V3_THRESHOLDS = {
    "answer_score": 0.40,
    "fact_coverage": 0.39,
    "uncovered_ack": 0.44,
    "gold_hit": 0.37,
}
FAITHFULNESS_MIN = 0.75
HONEST_REFUSAL_MIN = 0.40  # 12 no-study cases: ±14 pts per run, so a wide margin
GATE_MIN_PASS_RATE = 0.95
MAX_COVERAGE_ERRORS = 3  # the judge occasionally repeats an index; parse retries, then errors


@pytest.mark.eval
class TestV3Thresholds:
    @pytest.mark.parametrize("metric", sorted(V3_THRESHOLDS))
    def test_metric(self, eval_results, metric):
        value = eval_results["aggregate_v3"]["all"][metric]["value"]
        assert value is not None, f"{metric} missing"
        assert value >= V3_THRESHOLDS[metric], (
            f"{metric} {value:.3f} below threshold {V3_THRESHOLDS[metric]}"
        )

    def test_honest_refusal(self, eval_results):
        value = eval_results["aggregate_v3"]["all"]["honest_refusal"]["value"]
        assert value is not None and value >= HONEST_REFUSAL_MIN, (
            f"honest refusal {value} below {HONEST_REFUSAL_MIN}"
        )

    def test_faithfulness(self, eval_results):
        score = eval_results["aggregate"]["faithfulness"]["mean"]
        assert score >= FAITHFULNESS_MIN, (
            f"Faithfulness {score:.3f} below threshold {FAITHFULNESS_MIN}"
        )


@pytest.mark.eval
class TestAnswerRelevancyGate:
    def test_gate_pass_rate(self, eval_results):
        gate = eval_results["aggregate"].get("answer_relevancy_gate", {})
        rate = gate.get("pass_rate")
        assert rate is not None, "Missing answer_relevancy_gate pass_rate"
        assert rate >= GATE_MIN_PASS_RATE, (
            f"Answer-relevancy gate pass-rate {rate:.3f} below {GATE_MIN_PASS_RATE} "
            f"(failures: {gate.get('failures')})"
        )


@pytest.mark.eval
class TestNoErrors:
    def test_no_case_errors(self, eval_results):
        errors = [r for r in eval_results["results"] if r.get("error")]
        assert not errors, (
            f"{len(errors)} test case(s) had errors: "
            + ", ".join(f"{r['id']}: {r['error'][:60]}" for r in errors)
        )

    def test_no_errored_metrics(self, eval_results):
        errored = eval_results["aggregate"].get("errored_metrics", [])
        assert not errored, (
            f"{len(errored)} metric(s) errored (excluded from aggregates): "
            + ", ".join(f"{e['id']}/{e['metric']}" for e in errored)
        )

    def test_few_coverage_errors(self, eval_results):
        errs = eval_results["aggregate_v3"]["all"]["coverage_errors"]
        assert len(errs) <= MAX_COVERAGE_ERRORS, f"coverage judge errored on {errs}"


@pytest.mark.eval
class TestNoCatastrophicFailures:
    def test_no_zero_faithfulness(self, eval_results):
        zero = [r["id"] for r in eval_results["results"]
                if ((r.get("scores") or {}).get("faithfulness") or {}).get("score") == 0.0]
        assert not zero, f"Faithfulness 0.0 (nothing supported) on: {', '.join(zero)}"
