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
Since 2026-12-12: Gemini 4 Hydrogen at thinking `low`, the same prompts and structured outputs. The writer moved
to Claude Sonnet 5.5, and the judge stays on a different model family: on the same Sonnet answers a Claude Haiku
judge was 2–3.5 answer-score points more favourable to Sonnet than Hydrogen was, on both halves. Hydrogen's coverage
verdicts agree with Haiku's 91–96% (kappa 0.82–0.91); planted errors: fabricated cited findings 15/15, "may" →
"has been proven" 13/15, none passed (the same as Haiku). Hydrogen puts faithfulness at ~99%: it catches invented
and plainly overstated findings, not a hedge restated slightly more firmly (Haiku flagged those, ~85%).

Dec 7–12 the judge was Claude Haiku 5.5 at medium effort; the sections below written then quote its numbers.
The current numbers for every configuration, all under Hydrogen, are in "All configurations under the Hydrogen
judge" at the end.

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
(`GEMINI_SERVICE_TIER=flex`, eval scripts only) costs ~$3.60 Anthropic (Sonnet answers, standard tier) + ~$1 Voyage + ~$2 Gemini Flex (Hydrogen judge);
cheap prompt trials on frozen passages: `scripts/prompt_trial.py`.

## Improvement 1: 10 passages + per-part "research doesn't cover this" (shipped Dec 2026)
Config: `RERANK_TOP_N` 5 → 10, `RERANK_PER_PAPER_CAP` 2 → 3, and `SYSTEM_PROMPT` rule 4 rewritten to check
each part of the question against the sources and flag uncovered parts. Report: `run_v3_shipped_haiku.json`
(fresh end-to-end run, hole-filled), canonical fixture `rag_outputs_fixture_v3_shipped.json`.

Shipped minus previous config, paired per case, all 100 questions (Haiku judge):
| answer score | facts | gaps acknowledged | gold hit | in-pool | faithfulness |
|---|---|---|---|---|---|
| **+8.7 ±2.5** (42 better / 18 worse) | +5.4 ±2.8 | +15.1 ±4.1 | +11.2 ±2.3 | −1.1 ±1.2 | −0.1 ±1.6 |

| Answer score | Before | After |
|---|---|---|
| All | 50.3% | 58.1% |
| Direct | 63.6% | 69.2% |
| Personal | 47.8% | 58.3% |
| Partial | 42.3% | 46.8% |
| No-study | 70.0% | 85.0% |

How it was found:
- Rank diagnostic on the baseline: for ~13% of facts the best gold passage sat at ranks 6–10 or was cut by the
  per-paper cap. 10 passages alone (cap 3): gold reaching the generator +13.5 pts, facts in answers +8.5, but
  the bot stopped flagging uncovered parts (−15.8): with more loosely related passages it answered them instead.
  Net answer score flat (Gemini Hydrogen judge, before the judge switch).
- Prompt fix tuned cheaply on frozen passages (`scripts/prompt_trial.py`): four rule-4 variants developed on
  half A of a stratified split, checked on half B. The chosen variant (honesty +21, facts −5 vs the old prompt
  on half B) beat a stricter one that didn't generalise and a lean one that lost most of the honesty gain.
  Half B informed that choice, so the full-set run above is the result to cite.
- Cross-check under the previous judge (Gemini 4 Hydrogen): answer +6.6 ±2.2, same direction. Hydrogen's
  faithfulness −3.4 came from sentences labelled "General advice (not from the research)", which the current
  judge's rules exempt.

Known costs and limits: per-part honesty instructions cost some facts whatever the wording; the generator
often states hedged findings more firmly than its sources (visible in faithfulness, unchanged by this
change; a candidate prompt fix). ~5k more generator input tokens per answer (~$0.002).

## All configurations under the Hydrogen judge (2026-12-12)
Every configuration re-judged by Gemini 4 Hydrogen @ low, all 100 questions, paired per question. Rows 1–3 are
full runs (`run_v3_{production,shipped,relcheck}_hydrogen.json`); rows 4–5 are the same 100 questions answered
on the relevance-check run's frozen passages (`eval_v3/prompt_trials/rc_{current,sonnet}_med_{A,B}_hjudge.json`).

| | Answer score | Facts | Gaps acknowledged | Faithfulness |
|---|---|---|---|---|
| 1. Baseline (5 passages) | 52.7% ±2.5 | 48.8% | 61.7% | 98.9% |
| 2. + 10 passages, per-part prompt | 60.1% ±2.6 | 54.6% | 72.8% | 99.4% |
| 3. + relevance check | 63.6% ±2.6 | 61.8% | 67.9% | 99.6% |
| 4. + Hydrogen writer thinking `medium` | 72.4% ±2.3 | 68.4% | 81.5% | 99.4% |
| 5. **+ Claude Sonnet 5.5 writer @ medium (current)** | **74.2% ±2.1** | **68.4%** | **87.7%** | **98.8%** |

Paired: 2 vs 1 answer +7.0 ±2.2; 3 vs 2 +4.1 ±2.1 (facts +6.5, gaps −3.9); 5 vs 4 +1.1 ±1.4 (facts −0.1 ±1.9,
gaps +3.8 ±2.2, faithfulness −0.6 ±0.4); 5 vs 1 **+20.9 ±2.5** (66 better / 8 worse), facts +19.5 ±2.9,
gaps +27.3 ±4.7.

### The Sonnet writer
Sonnet 5.5 @ medium vs Hydrogen @ medium, frozen passages, per half (Hydrogen judge): A +3.2 ±2.1, B −1.0 ±1.9.
A tie on quality; it shipped for speed: first visible word 4.8 s vs 12.7 s on average (writer only, 10 streamed
questions; 3 of 10 under 1 s), whole answer 13.6 s vs 16.7 s, ~20% shorter answers, ~3.6¢ vs ~3.8¢ per chat.
Sonnet @ low: facts −3.7 ±3.0 on half A under Hydrogen (Haiku judge: +1.4), so not used. If Claude fails before
its first word the chat falls back to Hydrogen.

## Bottom-line summary + folded research (shipped Dec 2026)
Rule 7 in `SYSTEM_PROMPT`: open with "**Bottom line:**" and 2–3 sentences leading with the most useful supported
answer, uncovered parts in one short clause; the chat shows it on top and folds the details. Trials on frozen
passages, Sonnet @ medium, Hydrogen judge, vs the same writer without the rule:
| | Answer | Facts | Gaps | Faithfulness | Bottom line alone (facts / gaps / answer) |
|---|---|---|---|---|---|
| v10 "takeaway for each part" (100 q) | −1.7 ±1.2 | −1.8 ±1.6 | −1.6 | +0.1 | 35% / 78% / 48%, 73 words |
| **v11 "lead with the most useful answer" (100 q, shipped)** | **−1.9 ±1.2** | **−3.5 ±1.6** | +0.2 | −0.2 | 35% / 69% / 45%, 64 words |
v11 was worded after reading v10's half-A summaries (they mostly listed what the research doesn't cover); half B was
held out: answer −2.0 ±1.9, facts −4.1 ±2.1. Split success 100/100 in both. The fact cost is real (~2 SE) and was
accepted for readability; the planned coverage-signal fix (tell the writer which parts are covered) is the lever to
win it back. Current system, all 100: answer 71.8% (+19.0 ±2.4 vs the eval v3 baseline), facts 65.0%, gaps 87.7%.

## Fresh end-to-end run of the current system (2026-12-12)
Live pipeline (Haiku rewrite + relevance check, rerank-3, Sonnet 5.5 @ medium with the bottom-line rule), all 100
questions, Hydrogen judge: `run_v3_sonnet_bl_hydrogen.json` (fixture `rag_outputs_fixture_v3_sonnet_bl.json`).
| | All | Direct | Personal | Partial | No-study |
|---|---|---|---|---|---|
| answer_score | **73.7% ±2.2** | 81.8% | 73.9% | 64.7% | 95.0% |
| fact_coverage | 67.6% ±3.1 | 80.8% | 69.7% | 49.5% | — |
| uncovered_ack | 87.6% ±2.6 | 90.9% | 85.3% | 87.3% | 95.0% |
| gold_hit | 64.5% ±3.1 | 79.8% | 66.0% | 45.2% | — |
| in_pool_indep | 83.0% ±2.8 | 98.7% | 82.0% | 68.9% | — |
| honest_refusal | 11/12 | | | | 11/12 |
| faithfulness | 99.0% | | | | |
Paired: vs the eval v3 baseline +19.8 ±2.5 (61/7); vs the frozen-passage estimate of the same system (71.8) +0.9 ±1.5.
All 100 answers by Sonnet (no fallback) and all 100 split into a bottom line. Not yet hole-filled: 64 unjudged top-10
passages in 46 cases (7.3%), which can only raise gold_hit. Cost ~$6.70.

