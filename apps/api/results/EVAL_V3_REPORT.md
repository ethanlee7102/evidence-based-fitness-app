# Answer eval v3: real questions, gold passages per fact

Replaces the 100-case answer eval written for the 195-paper corpus. Full method and every decision:
`tests/eval/eval_v3_protocol.md`. Dataset: `tests/eval/test_dataset_v3.json`.

## Why
An audit of the old set against the current 768-paper corpus found it had stopped measuring the system:
85% textbook-style questions (real traffic is ~70% personal situations), 11 of 100 cases with an expected
fact the corpus contradicts or doesn't support, and a topic spread that fit the old corpus. It also could
not tell a retrieval failure from a gap in the corpus, which matters now that retrieval is what we tune.

## The set
- 100 cases: 87 real Reddit questions (May–Aug 2026, nine communities, never used for corpus selection or
  tuning) + 12 kept old cases as continuity anchors + 1 out-of-scope case. Strata: personal 40, direct 21,
  partial 27, no_study_answer 12. Categories follow the corpus's paper share.
- Each case: its asks, 2–5 atomic expected facts, and `uncovered_asks` (parts no study in the library
  answers). Every fact lists **every** corpus chunk that states it (377 facts).
- Built by subagents with human calibration: candidate pool from three methods (production top-150, BM25,
  the agent's own searches), a calibration batch the user hand-checked (rules tightened after it), an
  independent verification pass, a fix-up pass, and post-hoc judging of every unjudged chunk a run puts in
  its top-k (hole filling). Not fully human-reviewed: report it as AI-built with human calibration.

## Metrics (`src/core/eval/gold.py`, `report_v3.py`, `binary_judge.judge_coverage`)
| Metric | Unit | Meaning |
|---|---|---|
| answer_score (headline) | facts + uncovered asks | facts the answer conveys + gaps it acknowledges |
| fact_coverage | fact | the answer conveys the expected fact |
| uncovered_ack | uncovered ask | the answer says the research doesn't cover that part |
| honest_refusal | no-study case | every uncovered ask acknowledged |
| gold_hit | fact | a gold chunk reaches the generator (no judge) |
| in_pool_indep | fact | an independently found gold chunk is in the ~150 candidate pool |
| faithfulness | answer claim | the claim is backed by the retrieved chunks |

Every number has a standard error clustered by case; configs are compared on paired per-case differences.
A missed fact is always a retrieval or answer failure, never a corpus gap (corpus gaps are uncovered asks).

## Judge
Claude Haiku 5.5 at medium effort, structured outputs with the reasoning written before each verdict,
prompt rules that skip the user's own details / definitions / labelled general advice and mark statements
more certain than their source as unsupported. Validated against Gemini 4 Hydrogen (coverage agreement
91–96%, kappa 0.82–0.91, including answers not used to write the rules) and a planted-error test
(fabricated cited findings caught 15/15; "may" → "has been proven" 13/15, none passed). Under this judge
faithfulness measures over-claiming, so compare it between configs rather than reading its level.

## Baseline (shipped config: top-5, cap 2; judge Haiku 5.5 @ medium) — `run_v3_production_haiku.json`
| | All | Direct | Personal | Partial | No-study |
|---|---|---|---|---|---|
| answer_score | 50.3% ±2.4 | 63.6% | 47.8% | 42.3% | 70.0% |
| fact_coverage | 48.8% ±3.1 | 65.7% | 47.6% | 33.3% | — |
| uncovered_ack | 53.7% ±4.5 | 45.5% | 48.5% | 55.6% | 70.0% |
| gold_hit | 46.4% ±3.0 | 61.6% | 48.1% | 26.9% | — |
| in_pool_indep | 83.0% ±2.9 | 98.7% | 82.7% | 67.6% | — |
| honest_refusal | 7/12 | — | — | — | 7/12 |
| faithfulness | 85.4% | | | | — |

The gap between in-pool (83%) and gold hit (46%) is the headline finding: the right passage is usually
retrieved but ranked out of the top 5.

## Running it
See the protocol, section "Running the v3 eval". A full run on the Gemini Flex tier
(`GEMINI_SERVICE_TIER=flex`, eval scripts only) costs ~$1.30 Gemini (answers) + ~$1 Voyage + ~$0.25
Anthropic (judge); cheap prompt trials on frozen passages: `scripts/prompt_trial.py`.
