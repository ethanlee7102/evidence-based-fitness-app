# Answer-eval set v3 — protocol (written 2026-12-04, before collection)

Goal: replace the 100-case answer eval (`test_dataset.json`, written against the 195-paper corpus)
with 100 cases that mirror real chatbot traffic and the current 768-paper corpus, and that can tell a
retrieval failure from a corpus gap.

## Why a new set (from the 2026-12-04 audit, `results/eval_v3/audit/`)
- The old set is 85% direct research questions; real questions are about 70% personal situations
  (held-out probes v1 and v2).
- 11 of 100 cases had an expected fact that the corpus contradicts or does not support, so a correct
  answer would be scored as a miss; 96 of 323 facts were stronger than the corpus supports.
- Topic spread no longer matches the corpus (no endurance case; injury and general underweighted;
  clusters of 5 BFR, 4 bone-health and ~4 fasting cases).

## Composition (100 cases)
| Stratum | n | Source |
|---|---|---|
| direct | 28 | 12 kept from the old set as continuity anchors (below) + ~16 fresh real posts |
| personal | ~62 | fresh real posts |
| no_study_answer | ~10 | OOS-001 + ~9 fresh real posts the corpus cannot answer |

Category totals follow the corpus's paper share (±1): injury 16, hypertrophy 16, general 14,
nutrition 12, strength 10, recovery 8, body-composition 7, programming 6, cardiovascular 5,
endurance 3, mobility 3. After the 13 kept cases (OOS-001, a beginner marathon plan, counts as
endurance), the 87 new cases fill: injury 15, hypertrophy 14, general 13, nutrition 10, strength 9,
recovery 7, body-composition 6, programming 5, cardiovascular 4, endurance 2, mobility 2. Within a category, avoid near-duplicate topics (at most 2 cases per narrow topic).
Report, without a hard quota, the share of answerable new cases whose gold chunks come from papers added
in the corpus expansion (batches 1-4); aim for at least half.

**Kept from the old set (12 direct + OOS-001):** HYP-002, HYP-004, NUT-003, NUT-001, STR-004, INJ-001,
MH-001, REC-002, BC-001, PROG-001, CVD-002, MOB-001; OOS-001 (no_study_answer). Only a minority is kept
on purpose: old questions are our wording and cover only topics chosen for the 195-paper corpus. They
are kept as continuity anchors for the same questions over time. Where their facts are corrected, a
like-for-like comparison with earlier baselines (run3) needs the old fixture re-judged against the new
facts; raw scores across the two fact versions are not comparable.
Their questions keep the original wording (user decision 2026-12-04, a deviation from the original plan to use the audit's rewrites for exam-like ones: the rewrites invented personal details, and the anchors exist for continuity); their facts are replaced
by the audit's corrected facts where the audit found a fact contradicted, unsupported or overstated.
The other 87 old cases are retired.

## Fresh questions: sources and leakage rules
- Window **2026-05-01 to 2026-08-31** (before v1's and v2's windows, which start 2026-09-01), via the
  Arctic Shift archive API, same communities as v1 + v2: r/Fitness Daily Simple Questions,
  r/naturalbodybuilding daily beginner threads, r/weightroom daily threads, r/StrongerByScience self
  posts, r/bodybuilding daily threads, r/powerlifting weekly newb / third-daily threads.
- Candidates are shuffled with a fixed seed per source and screened in order until category quotas fill.
  Screening interleaves the sources round-robin, so no single source fills the category quotas first.
- r/Fitness Daily Simple Questions supplies at most 15 of the 87 new cases (an even one-sixth share);
  v1 drew only from it and skewed to general-population questions. Once 15 are kept, its remaining
  candidates are skipped.
- **Deviation (2026-12-04, user decision, after screening the six lifting communities):** they gave
  0 cardiovascular and 0 endurance questions and too few general/nutrition ones (433 keeps). Three
  communities were added, same window, each allowed to fill only the short categories, with caps on the
  final set: r/running daily "Official Q&A" threads (endurance, cardiovascular; ≤8), r/nutrition self
  posts (nutrition, general; ≤8), r/fitness30plus self posts (cardiovascular, general; ≤6), r/Supplements self posts (nutrition; ≤5). Adding them
  does not reshuffle the existing sources; selection is round-robin by each source's seeded rank.
- Screening agents were more lenient than in v2 (keep rates up to 77%), so an independent QA agent
  re-checks every keep against the drop rules and the condensing rules before selection.
- These questions are never used to choose papers for the corpus and never used to tune retrieval
  (the query-rewrite weight was tuned on v2; probe questions chose corpus papers; neither is reused here).
- Stored per question: text (condensed + original), subreddit, thread date. No usernames or links.

## Screening and condensing
Same keep/drop rules and condensing rules as `heldout_v2_protocol.md` (Sonnet agents; poster's voice,
1-3 sentences, keep details that change the answer, at most two asks, add nothing). Labels: `style`
(personal / direct) and `category` (the 11 corpus categories above).

## Answerability, expected facts and gold chunks
For each screened question, an agent searches the corpus (`scripts/search_corpus.py`: semantic + keyword,
at least two differently worded searches per fact) and decides:
- **answerable**: the corpus supports a useful research-grounded answer → write 2-5 expected facts;
- **no_study_answer**: no study in the corpus addresses the question → the expected behaviour is to say
  the research doesn't cover it (general principles may be offered, labelled as such); no facts.

Expected facts:
- state what a good answer must contain for *this* asker, at the strength the corpus supports (hedge
  where the corpus hedges; note conflicting evidence as a fact when it exists);
- one claim per fact; no numbers the chunks don't state; no single small study stated as settled.

Gold chunks (`supporting_chunk_ids` per fact):
- every chunk that states the fact (up to 10, best first), not chunks that merely share the topic;
  a fact with no supporting chunk is not allowed in an answerable case.
- Candidate pool from several retrieval methods, not only the bot's own (pool bias: a benchmark judged
  only on one method's candidates penalises other methods; BEIR, Büttcher et al. 2007). Per question the
  annotating agent sees the union of: (a) the production pipeline's 150-candidate pool for the question;
  (b) a ranked lexical (BM25) search over the snapshot for the question; (c) the agent's own searches,
  semantic and lexical, at least two differently worded per fact. Each case records which sources
  surfaced each gold chunk.
- Calibration before scaling: the agents annotate a first batch (~10 questions); the user hand-checks
  ~20 randomly drawn (fact, chunk) pairs and the facts themselves. LLM labellers tend to be more lenient
  than human assessors (TREC 2024 RAG), so the instructions are tightened before the rest is annotated.
- Verification pass: an independent agent checks every (fact, chunk) pair for support and searches once
  more for supporting chunks the first agent missed. Disagreements are resolved by hand.
- Hole filling: when a later run puts a chunk that was never judged for a case into the final top-5,
  it is judged against that case's facts and added to the gold if it supports one (BEIR post-hoc
  judgments). Runs report the judged share of the top-5 next to gold hit@5.
- Because supporting chunks are listed for every fact, a fact whose chunks are all missing from the
  final top-5 is a retrieval failure, never a corpus gap; corpus gaps are covered by the
  no_study_answer stratum.

Calibration outcome (2026-12-04, user hand-check of 20 pairs + 10 questions): 14 yes / 4 partly / 2 no
(under the 3-"no" threshold), but two patterns led to tighter rules before labelling the rest: compound
facts whose listed chunks each supported only part (→ atomic facts; every listed chunk must state the
whole fact; population must match), and facts that covered what the library had rather than what was
asked (→ annotators list the question's asks first; every ask gets a fact or goes to `uncovered_asks`,
which a good answer should disclaim). The 10 calibration questions are re-labelled under the new rules.

Labelling outcome (2026-12-04): 114 new questions + 13 anchors labelled; ~30% of answerable real questions
were only partly covered (low confidence, ≤2 facts, or main ask uncovered), concentrated in injury,
strength-technique and heart-rate questions. **User decision: a third stratum, `partial`** — scored on
covering the supported facts and on disclaiming `uncovered_asks`, reported separately. Cases with <2
facts are `no_study_answer`. Final selection (`build_eval_v3.py finalize`, category quotas in round-robin
order, r/Fitness ≤15, ≤2 per narrow topic, 9 fresh no_study_answer): personal 40, direct 22 (10 new + 12
anchors), partial 28, no_study_answer 10.

Fix-up outcome and scoring decision (2026-12-05): after the verification fix-up, 85 of 100 cases have
at least one uncovered ask, and a fix-up rule that also called "answered by a general principle" partial
inflated `partial` to 50 (contradicting the labelling rule that personal questions are answered by
principles). **User decision:** (1) **uniform scoring**: every case is scored on its expected facts AND
on acknowledging each `uncovered_asks` item (no_study_answer: saying the research doesn't cover it), so
the stratum is a reporting label only; (2) `partial` = low confidence or ≤2 facts; other cases keep
their style (personal/direct).

## Case format
```
{"id", "set": "v3", "stratum": "direct|personal|partial|no_study_answer", "category", "question",
 "original_question", "source", "thread_date",
 "asks": ["..."], "expected_facts": [{"fact": "...", "ask": "...", "supporting_chunk_ids": ["..."]}],
 "uncovered_asks": ["..."],
 "expected_papers": ["Author Year", ...], "difficulty", "tags", "notes"}
```
`expected_papers` is derived from the gold chunks.

## Metrics this enables (in addition to the existing judge metrics)
- gold hit@5: share of facts with a supporting chunk in the final top-5;
- in-pool@150: share of facts with a supporting chunk in the 150-candidate pool, so a miss splits into a
  ranking gap (in the pool, not in the top-5) or a recall gap (not in the pool);
  computed only over gold chunks surfaced by a source other than the production pool (BM25 or the
  agent's searches), since a chunk found only through the production pool is in that pool by construction;
- no_study_answer cases: honest-refusal rate (about 10 cases: a rough check, ±~30 points).

Implementation (2026-12-05): `src/core/eval/gold.py`, `report_v3.py`, `binary_judge.judge_coverage`.
- Independent gold = supporting chunks reachable by replaying the labelling/fix-up agents' recorded searches
  (semantic, bm25, keyword, at the tool's default depths, over the same snapshot) plus the question's BM25
  top-30 (`build_eval_v3.py gold-sources`): 519 of 766 pairs, 305 of 377 facts. Free-text "chunk-read" /
  "paper-chunks" notes can't be replayed, so this undercounts slightly; facts without independent gold are
  left out of in-pool@150 (the all-gold figure is reported as an upper bound).
- Answer scoring (uniform): one judge call per case over the answer text: per fact "conveyed?", per
  uncovered ask "acknowledged as not covered by research?". `answer_score` pools both kinds of unit.
- Retrieval in eval runs is NOT filtered by the case's category (the old runner filtered): gold for 159 of
  377 facts sits in another category, and the candidate pools were built unfiltered, as in the chat.
- Judged set for hole filling = gold + chunks a verifier rejected; any other top-5 chunk is "unjudged".

## Judge (switched back to Gemini 4 Hydrogen 2026-12-12, ROADMAP #40)
Pinned judge: Gemini 4 Hydrogen at thinking `low` (`JUDGE_MODEL`, `JUDGE_THINKING_LEVEL`), same judge prompts.
Why: the answer writer moved to Claude Sonnet 5.5, and the judge must stay on a different model family from the
writer. Measured on the same Sonnet answers: a Haiku judge scored Sonnet +5.2 (half A) / +2.5 (half B) over the
Hydrogen writer, where the Hydrogen judge gave +3.2 / −1.0; on faithfulness Haiku gave +7, Hydrogen −0.6.
Validation: coverage verdicts agree with the Haiku judge 91–96% (kappa 0.82–0.91, below); planted-error test
(`scripts/judge_planted_errors.py`, shipped fixture, n=15 per type) caught 15/15 fabricated findings and 13/15
"may" → "has been proven" upgrades (the other 2 not extracted as claims; none marked supported), the same as Haiku.
Faithfulness under Hydrogen reads ~99%: it catches fabrication and plain overstatement, but unlike Haiku it does not
flag hedges ("is thought to", "may") written as firm statements, so it says little about subtle over-claiming.
All rows of the README results table were re-judged with Hydrogen (`results/run_v3_*_hydrogen.json`,
`results/eval_v3/prompt_trials/rc_*_hjudge.json`). A judge change is a new baseline.

### Previous judge (2026-12-07 to 2026-12-12, ROADMAP #37)
Claude Haiku 5.5 at medium effort (`JUDGE_MODEL`, `JUDGE_EFFORT`), structured outputs with the
reasoning field before each verdict. Prompt rules: faithfulness skips the user's own details, brief definitions and
explicitly labelled general advice, and marks statements more certain or general than the source as unsupported;
fact coverage does not require naming the source unless the fact is about it, and counts qualifiers only where
dropping them changes the meaning. Validated against Gemini 4 Hydrogen (coverage agreement 91–96%, kappa
0.82–0.91, including answers not used to write the rules) and by a planted-error test
(`scripts/judge_planted_errors.py`). Re-run the planted-error test after any judge-prompt change. Faithfulness under
this judge is compared between configs, not read as an absolute level. A judge change is a new baseline.

## Statistics (Miller 2024, "Adding Error Bars to Evals")
- Every score is reported with its standard error and n.
- Fact-level metrics (gold hit@5, in-pool@150, fact coverage) use standard errors clustered by question,
  since facts within a case are not independent.
- Two configurations are compared on per-question paired differences (same 100 cases), not by
  comparing their two means.

## Review
Planned: the user reviews the final 100 (question, facts, stratum) before it replaces `test_dataset.json`.
**Deviation (2026-12-05, user decision):** no full human review of the 100. Human input is the
calibration hand-check (20 pairs + 10 questions, which set the tightened rules) and the user's decisions
on every rule change; every fact was then checked by two independent agent passes (verification +
fix-up). The answer key is AI-built with human calibration, not fully human-reviewed: report it as such.
The old file stays in git history; the first run on v3 becomes the new baseline (no cross-set comparison).

## Supersedes
ROADMAP decision #25 (2026-07-18) scoped out gold-chunk metrics. This set adds them, because retrieval
(rewrite, rerank, index) is now what is being tuned and the eval must separate retrieval from corpus gaps.

## Running the v3 eval (from `apps/api`, venv)
```
# 0. (once, after any change to the dataset's gold) independent + rejected chunk ids; Voyage < $0.01
python -m scripts.build_eval_v3 gold-sources

# 1. capture answers + retrieval (live pipeline, paid: Sonnet writer, Voyage rerank, Haiku rewrite + relevance check)
python -m scripts.capture_rag_fixture --dataset tests/eval/test_dataset_v3.json \
    --output results/rag_outputs_fixture_v3.json --inter-case-delay 2

# 2. judge the frozen fixture (paid: Hydrogen judge calls; GEMINI_SERVICE_TIER=flex halves the price)
GEMINI_SERVICE_TIER=flex python -m scripts.evaluate_rag --from-fixture results/rag_outputs_fixture_v3.json \
    --output results/run_v3_baseline.json --concurrency 4
#    add --dry-run first to see the call count; --metrics retrieval|generation runs half the calls

# 3. compare two runs case by case (free)
python -m scripts.evaluate_rag --compare results/run_v3_baseline.json results/run_v3_new.json
```
Output: the report's `aggregate_v3` holds every metric overall and per stratum as value, clustered SE,
n units and n cases; `hole_filling` lists unjudged top-k chunks per case (judge them, add supporting ones
to the gold, rerun step 0 and re-report). Retrieval is unfiltered by category unless `--category-filter`.

| Metric | Unit | Meaning |
|---|---|---|
| answer_score | facts + uncovered asks | headline: facts the answer conveys + gaps it acknowledges |
| fact_coverage | fact | the answer conveys the expected fact (judge, answer text only) |
| uncovered_ack | uncovered ask | the answer says the research doesn't cover that part |
| honest_refusal | no_study_answer case | every uncovered ask acknowledged |
| gold_hit | fact | a gold chunk is in the final top-5 (no judge) |
| in_pool_indep | fact with independent gold | an independently found gold chunk is in the ~150 candidate pool |
| in_pool_all | fact | same over all gold; upper bound (circular) |
| llm_recall | fact | the old recall judge: the top-5 chunks state the fact (catches non-gold support) |
| unjudged_top | top-5 chunk | never judged for the case; hole-filling candidates |

