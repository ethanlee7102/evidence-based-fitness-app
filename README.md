# Load Theory

[![CI](https://github.com/ethanlee7102/evidence-based-fitness-app/actions/workflows/ci.yml/badge.svg)](https://github.com/ethanlee7102/evidence-based-fitness-app/actions/workflows/ci.yml)

Load Theory is a full-stack workout logger with an exercise-science research assistant built in. The assistant answers training and nutrition questions from a library of 768 peer-reviewed papers (24,257 passages) and cites a source for every claim. Most of the engineering went into evaluation: building a way to measure whether the answers are actually correct and useful for real users, checking that the measurement itself can be trusted, and then using it to improve retrieval.

The current eval is 100 real questions from fitness communities, each with an answer key that lists every passage in the library stating each expected fact. Since that eval was built, measured changes raised the overall answer score from 53% to 74% (+19.8 points, ±2.5, compared question by question, on a fresh end-to-end run of the live pipeline). The system now includes 68% of the expected facts in its answers (up from 49%) and says "the research doesn't cover this" for 88% of the parts no study answers (up from 62%). The last two changes were shipped for the reader, with their cost measured: a faster writer (the first word arrives about 8 seconds sooner, at equal quality), and a short "Bottom line" summary on top of every answer with the research folded below it (about 2 points of answer score, traded for a 64-word answer most readers will actually read). Every change was tested against the version before it, most were confirmed on questions held out from tuning, and more ideas were rejected than shipped.

## Highlights

- **An eval built from real traffic.** 100 real Reddit questions (mostly personal "here's my situation" questions, like real users ask), 377 expected facts, and for every fact the full list of passages that state it. A miss can be traced to its cause: the right passage wasn't retrieved, was retrieved but ranked too low, or the library doesn't cover the topic at all.
- **Honest scoring.** Answers are scored on the facts they include *and* on admitting what the research doesn't cover. Every number has an error bar clustered by question, and changes are compared question by question.
- **A judge that was checked, not assumed.** The judge (Gemini 4 Hydrogen) was validated against a second model (91–96% agreement) and tested on answers with planted errors (caught 28 of 30). It runs on a different model family from the writer, and that turned out to matter: when the writer moved to Claude, a Claude judge rated it more favourably than the Gemini judge did on both halves of the eval.
- **Changes are measured, not assumed.** I tested a reranker that made results worse, worked out why, and replaced it; tuned a query rewrite on held-out real questions; used the new eval to find where answers lose facts and fixed the biggest losses first; and rejected four prompt changes and a 20× cheaper writer model because the eval showed they didn't help; and switched writers only after two judges and a held-out half agreed it didn't cost quality.
- **Honest about its limits.** The weakest numbers are reported, along with what's planned for them.
- **Instrumented.** Every query is traced with a latency breakdown, the passages retrieved, and whether the answer was grounded, so a bad answer can be debugged without rerunning it.
- **Every tool choice has a reason.** What I built from scratch, what I used a framework for, and what I rejected are listed below.

## Architecture

```
Ingestion (offline, per paper)
  PDF -> Docling + pymupdf extraction -> section-aware chunking
      -> Voyage embeddings (voyage-4-large, 1024d) -> Postgres + pgvector (half-precision HNSW)

Query (per question)
  question ──┬──> Voyage embedding -> pgvector fetch (150) ─┐
             └──> Claude Haiku 5.5 research-style rewrite   ├─> fused pool of 150 candidates
                    -> Voyage embedding -> pgvector fetch ──┘
           -> Voyage rerank-3, scored against the question and the rewrite (0.7 / 0.3 blend)
           -> Claude Haiku 5.5 relevance check: grades the top 30 per part of the question
              (1-3, quoting the answering sentence) -> 10 passages by grade, under a per-paper cap
              (falls back to the reranker's top 10 if the check fails)
           -> Claude Sonnet 5.5 (effort: medium) -> cited answer opening with a short "Bottom line"
              (shown first, the research folded below it), streamed over SSE,
              with progress events ("searching…", "found N studies, writing…") before the text
              (falls back to Gemini 4 Hydrogen if Claude fails before its first word)
  (follow-up questions are first rewritten into a standalone question by
   Gemini 3.5 Flash-Lite with thinking off)

App
  React + TypeScript (Vite)  <->  FastAPI  <->  Supabase Postgres (row-level security)
```

## The app

The research assistant lives inside a working product, with 38 REST endpoints, all behind row-level security so each user only sees their own data.

- **A guest demo with no sign-up.** One click signs a visitor in as a guest with 12 weeks of sample training, four starting routines (an upper/lower split that matches that history) and an example cited conversation. Guests get 10 questions a day, and can keep what they logged by saving with email or Google. Guest data is cleared after 3 days.
- **Workout logging.** Log from scratch or from a routine. Each set shows what you did last time (tap to copy it in), and checking off a set starts that exercise's rest timer if it has one. Work in progress survives closing the screen. History can be filtered by date, rating and exercise.
- **Plates on the bar.** For barbell lifts, each set shows the plates to load on each side as you type the weight, in kg or lb. A weight the plates can't make exactly is rounded to the closest one they can, using a fewest-plates search that is unit-tested against a brute-force list of every loadable weight.
- **A dashboard** with 12 weeks of weekly volume and the latest barbell top set drawn on the bar.
- **A 386-exercise library** with 2,890 EMG-backed muscle-activation mappings and each user's own stats per exercise.
- **Units** can be switched between kg and lb at any time. Weights are stored in kg and converted only for display.

## Evaluation (eval v3)

Full method: [`apps/api/tests/eval/eval_v3_protocol.md`](apps/api/tests/eval/eval_v3_protocol.md). Results: [`apps/api/results/EVAL_V3_REPORT.md`](apps/api/results/EVAL_V3_REPORT.md).

### Why I rebuilt it
The first eval was 100 questions I wrote for a 195-paper library. When the library grew to 768 papers I audited every case against it and found the eval had stopped measuring the system: 85% were textbook-style questions while real users ask mostly personal ones, 11 cases expected a fact the library contradicts or doesn't support (so a correct answer scored as a miss), and it couldn't tell a retrieval failure from a gap in the library. With retrieval now the thing being tuned, that last point mattered most.

### The set
- **100 cases:** 87 real Reddit questions from May–August 2026 (nine communities, never used to choose papers or tune anything), 12 kept old questions for continuity, and 1 out-of-scope question. Mix: 40 personal, 21 direct, 27 partly answerable, 12 the library can't answer.
- **Answer key:** for each question, its separate asks; 2–5 atomic expected facts; the parts no study covers; and for every fact *every* passage that states it, found by combining three search methods so the key isn't biased toward the system's own retriever.
- **How it was built:** AI agents did the labelling under rules I calibrated by hand-checking a first batch. An independent verification pass followed, and any passage a later run retrieves that was never checked gets judged and added if it supports a fact. It's AI-built with human calibration, not fully human-reviewed, and the docs say so.

### Metrics
| Metric | Measures |
|---|---|
| **Answer score** (headline) | facts the answer includes + uncovered parts it admits, over both |
| Facts included | expected facts the answer conveys |
| Gaps acknowledged | parts with no supporting study that the answer flags as not covered |
| Honest refusal | questions the library can't answer that the answer handles honestly |
| Gold reaching the generator | facts whose passage is among those the generator reads (no judge needed) |
| In the candidate pool | facts whose passage is among the ~150 candidates, counting only passages found independently of the system's own retriever |
| Faithfulness | answer claims backed by the retrieved passages |

Changes are compared question by question on the same 100 cases, with standard errors clustered by question (facts within a question aren't independent).

### The judge
Gemini 4 Hydrogen at low thinking, with structured JSON output and its reasoning written before each verdict. The judge must come from a different model family than the writer, so when the writer moved to Claude Sonnet the judge moved back from Claude Haiku 5.5 to Hydrogen. That was measured, not assumed: on the same Sonnet answers, Haiku's verdict on Sonnet vs Hydrogen was 2–3.5 points more favourable than Hydrogen's on both halves of the questions, and on faithfulness it gave Sonnet +7 where Hydrogen gave −0.6.

Getting a reliable judge took three fixes, found while testing Haiku and kept for every judge:
- **Malformed output.** 12–16% of Haiku's replies were unreadable JSON, so the output is constrained to a schema.
- **Verdict before reasoning.** With the verdict field first, the judge decided before thinking and sometimes contradicted its own reasoning, so the reasoning comes first.
- **Pedantry.** Definitions and the user's own details were flagged as unsupported, so there are narrow rules for what counts as a claim.

Checks on the judge:
- **Agreement:** Hydrogen and Haiku agree on 91–96% of fact verdicts (kappa 0.82–0.91), including answers not used to write the rules.
- **Planted errors:** Hydrogen caught 15 of 15 fabricated citations and 13 of 15 "may" → "has been proven" upgrades, letting none pass (the same as Haiku).
- **Faithfulness:** Hydrogen rates about 99% of answer claims as supported. It catches invented findings and plain overstatement, but it doesn't flag a hedged finding ("is thought to") restated a little more firmly, which Haiku did.

### Results
All 100 questions, the same judge (Hydrogen), compared question by question:

| | Answer score | Facts included | Gaps acknowledged | Faithfulness |
|---|---|---|---|---|
| Right after building eval v3 (5 passages) | 52.7% | 48.8% | 61.7% | 98.9% |
| + 10 passages and a per-part honesty prompt | 60.1% | 54.6% | 72.8% | 99.4% |
| + a relevance check that chooses the passages | 63.6% | 61.8% | 67.9% | 99.6% |
| + the writer thinks more (Hydrogen, `medium`) | 72.4% | 68.4% | 81.5% | 99.4% |
| + a faster writer (Claude Sonnet 5.5) | 74.2% | 68.4% | 87.7% | 98.8% |
| + a "Bottom line" summary first | 71.8% | 65.0% | 87.7% | 98.6% |
| **Current system, fresh end-to-end run** | **73.7%** | **67.6%** | **87.7%** | **99.0%** |

The last two system rows (Hydrogen thinking, Sonnet, bottom line) were measured on saved passages so each change could be compared one at a time; the final row is a fresh run of the whole live pipeline (new retrieval, relevance check and answers), which lands within noise of the row above (+0.9 ±1.5). Current vs the first row: answer score +19.8 ±2.5 (61 questions better, 7 worse), facts +18.3 ±2.8, gaps acknowledged +26.7 ±4.5, faithfulness unchanged; 11 of 12 questions the library can't answer are handled honestly. A reader who only reads the bottom line (64 words on average) gets 35% of the expected facts and 69% of the "not covered" flags.

How each change was found and tested:
- **More passages, plus a prompt fix.** The right passage was in the candidate pool for 83% of facts but in the top 5 for only 46%. Giving the generator 10 passages fixed that, but the bot then answered parts no study covers instead of flagging them, so the score didn't move. A prompt that checks each part of the question against the sources fixed that (+7.0 ±2.2). It was tuned on saved passages, on half the questions, and confirmed on the other half.
- **A relevance check picks the passages.** The right passage was in the reranker's top 30 for 75% of facts but in the 10 the generator saw for 58%. Splitting the question into parts and reranking for each part didn't help, and neither did asking a small model "which passages are relevant?". What worked was a stricter check: Claude Haiku 5.5 scores each of the top 30 passages from 1 to 3 for each part of the question, and may give a 2 or 3 only by quoting the sentence that answers it. On held-out questions it raised the right passage reaching the generator by 12 points; on a full run, +4.1 ±2.1 answer score and +6.5 facts. It adds about 3 seconds and $0.003 per question, and falls back to the reranker's choice if it fails.
- **The writer thinks more.** Four prompt changes (keep the source's certainty, use every source, a word limit, a short-answer-first format) each traded one score for another, so none shipped. A 20× cheaper writer (Claude Haiku 5.5) included 5–9% fewer facts, checked with two different judges. Raising Gemini's thinking from `low` to `medium` gave +5.1 ±1.9 on held-out questions, but it roughly doubled the wait before the first word.
- **A faster writer.** Claude Sonnet 5.5 at medium effort scored the same as Hydrogen: answer +1.1 ±1.4, facts −0.1, gaps acknowledged +3.8 (+3.2 on the tuning half, −1.0 on the held-out half). It starts writing much sooner: on 10 streamed questions the first word came after 4.8 s on average instead of 12.7 s. Answers are about 20% shorter and cost slightly less (~3.6¢ vs ~3.8¢). At low effort Sonnet was faster still but may drop facts (−3.7 ±3.0), so it runs at medium.
- **A bottom line first, the research folded.** Answers average ~500 words, and their first paragraph was often a disclaimer rather than an answer. The writer now opens with a 2–3 sentence "Bottom line" that leads with what the person should know or do; the chat shows it on top and folds the rest under "Show the research". A first version mostly listed what the research doesn't cover, so the rule was reworded to lead with the most useful supported answer. Measured cost on all 100 questions: answer −1.9 ±1.2, facts −3.5 ±1.6 (confirmed on the held-out half), gaps and faithfulness unchanged. I shipped it knowingly: most readers stop near the top, and the top is now an actual answer. The split is computed on the server, streams as its own event, and old answers without the label render as before.

The earlier version of this table used Claude Haiku 5.5 as the judge. It scored faithfulness at ~85% because it also counted hedged findings restated more firmly; Hydrogen doesn't, which is why faithfulness now sits near 99%.

### Earlier eval (v1)
The first harness is where the scoring method came from. I migrated the judge from a 1–5 rating to metrics computed from many yes/no judgments, the same way Ragas computes them, and cross-validated it against Ragas: recall 0.791 vs 0.786, r = 0.75. When Google retired Gemini 2.5 Flash, which was silently both my generator and my judge, I pinned the judge as its own setting and showed with a fixed-retrieval comparison that most of the resulting score drop was the judge, not the system. Those results are in the reports in [`apps/api/results/`](apps/api/results/) and the git history.

Alongside the judge there are deterministic checks that need no API calls:
- **Citation validator:** every cited `[Author, Year]` must map to a passage that was actually retrieved. On the current eval, 0 of 1,178 citations failed.
- **Format check.**
- **Verbatim-copy check.**

## Retrieval, measured

- **Reranker.** A local reranker (FlashRank, an MS-MARCO model) made retrieval *worse*: it mis-ranked dense scientific prose. Because the reranker sits behind a swappable interface, moving to Voyage's reranker was one class and a config change, and it beat plain vector search. It's now rerank-3.
- **Per-paper cap.** One paper often filled the top results, which reads as a thin answer. A hard cap hurt questions where one paper really is the answer, so I built a score-gated cap that only diversifies when the alternative passage is nearly as good. Single-paper answers fell from 64% to 38% with no quality loss.
- **Reference-list cleanup.** Reranking promoted reference-list entries, because a citation title is a dense keyword match. A content-based classifier, with every flagged passage reviewed before deletion, removed them, and the same review runs for each batch of new papers.
- **Query rewrite.** Real users ask casual, personal questions that score poorly against research text. Claude Haiku writes a short research-style version, and the reranker scores each candidate against both, blended 0.7 question / 0.3 rewrite. Replacing the question with the rewrite hurt; blending was the only option that helped significantly. Tested on 243 held-out real questions: nDCG@5 0.711 → 0.742 (p = 0.006), mostly on personal questions.
- **Vector search speed.** Deep fetches took ~600 ms and occasionally timed out. A half-precision HNSW index plus a query-plan fix brought the median to 219 ms with no timeouts, while matching exact search on 99.9% of the top 150.
- **10 passages instead of 5,** with the prompt change above (eval v3).

## Tools considered and rejected

The guiding rule: use a framework where it solves a problem I would otherwise have to solve, and build it myself where a framework would hide the system without saving real work.

| Decision | Choice | Reason |
|---|---|---|
| Retrieve-and-generate | Custom | The flow is a few direct HTTP calls. A framework would add a layer, not remove one. |
| Evaluation judge and metrics | Custom | Writing the metric prompts is the only way to understand what they measure; gold-passage metrics don't exist off the shelf. |
| Ingestion pipeline | Custom | Academic-paper header detection via bounding-box matching. No off-the-shelf tool handles these papers well. |
| Trace storage | Custom | Tied to this system's latency split and grounded flag, which generic tools don't capture. |
| Chunking | langchain-text-splitters | Recursive splitting is a solved problem. |
| Eval cross-validation | Ragas, plus a second judge model | Independent implementations are the point of a cross-check. |
| Embeddings and reranking | Voyage | Best measured fit for scientific text; 1024 dims fit pgvector natively. |
| Query rewrite | Claude Haiku 5.5, thinking off | Fastest and cheapest model that can fully turn thinking off; it sits in series before retrieval. |
| Passage selection | Claude Haiku 5.5 graded relevance check, thinking off | Measured: +6.4 gold passages reaching the writer, +5.3 facts in answers; a yes/no check and per-part reranking were flat. ~3s, ~$0.003/chat. |
| Answer writer | Claude Sonnet 5.5, effort medium (Gemini 4 Hydrogen as fallback) | Same answer quality as Hydrogen at medium thinking on both eval halves, with the first word ~8s sooner. Claude Haiku 5.5 as writer was 20x cheaper but conveyed fewer facts. The fallback keeps the chat working through an Anthropic outage. |
| Eval judge | Gemini 4 Hydrogen, thinking low | Different family from the writer (a Claude judge favoured the Claude writer); validated against Haiku and planted errors; ~$2 per eval run on the Flex tier. |
| v2 orchestration | LangGraph (planned) | A router with conditional retries is a state machine, where the abstraction is worth it. |
| Vector store | pgvector | One database for auth, data and vectors at this scale. |
| Local reranker | Rejected (FlashRank) | Measured: it degraded ranking on scientific prose. |
| Eval framework wrapper | Rejected (DeepEval) | Its Ragas module is a reimplementation, which would weaken the cross-check. |
| Dedicated vector DB | Rejected (Pinecone, Weaviate) | Unneeded at ~24,000 passages. |

## Tech stack

- **Frontend:** React, TypeScript, Vite and Tailwind.
- **Backend:** Python and FastAPI.
- **Data, auth and vector search:** Supabase Postgres with pgvector and row-level security.
- **Embeddings and reranking:** Voyage `voyage-4-large` and `rerank-3`.
- **Answer writer:** Claude Sonnet 5.5, with Gemini 4 Hydrogen as fallback.
- **Query rewrite and relevance check:** Claude Haiku 5.5.
- **Eval judge:** Gemini 4 Hydrogen.
- **Follow-up rewriting and chat titles:** Gemini 3.5 Flash-Lite.
- **Eval runs:** Gemini's half-price Flex tier.
- **Tests:** pytest for the API (offline suite) and Vitest for the web app's pure logic, such as the plate math.
- **CI:** GitHub Actions runs on every pull request: API lint and offline tests, then the web app's typecheck, lint, unit tests and build.

## Licensing of the paper library

Papers are open-access. CC-BY is the default; about 70 papers under non-commercial Creative Commons licenses were accepted where no CC-BY alternative existed. They're flagged in the library and need a licensing review before any commercial use. Every answer attributes its sources.

## What is not solved yet

- **Recall.** About one fact in seven never reaches the ~150 candidates, so no reranking can fix it. Planned: search separately for each part of a question, and add context to each passage (paper title, section, a short summary) before indexing.
- **Selection.** For about one fact in eight the right passage is in the reranker's top 30 but the relevance check doesn't pick it.
- **Honesty and completeness.** The bot flags 88% of the parts the research doesn't cover, and the bottom-line summary costs about 3.5 points of facts in the full answer. The relevance check already scores every passage for each part of the question, so the planned fix is to tell the writer which parts are covered and which aren't, instead of relying on the prompt.
- **Latency.** About 5 seconds for retrieval and the relevance check, then about 5 seconds of the writer thinking before the first word (sometimes under 1 second). The chat shows progress during the wait.
- **The judge is validated against another model and planted errors, not human labels.** A human-agreement study is still to do.

Planned after that is v2: a LangGraph router that sends a question to the literature, to the user's own logged workouts, or to the exercise library, with a judge step that can trigger a bounded retry.

## Running locally

Prerequisites: Node 18+, pnpm 9+, Python 3.11+, and a Supabase project.

```bash
# install dependencies
pnpm install

# backend environment
cd apps/api
python -m venv venv
source venv/bin/activate        # venv\Scripts\activate on Windows
pip install -r requirements.txt
```

Apply the migrations in `supabase/migrations/` in order against your Supabase project. Then set environment variables (see `apps/api/.env.example`):

```bash
# apps/api/.env
SUPABASE_URL=...
SUPABASE_SECRET_KEY=...
SUPABASE_ANON_KEY=...         # per-request, row-level-security-scoped clients
VOYAGE_API_KEY=...            # embeddings and reranking
GOOGLE_API_KEY=...            # fallback writer, follow-up rewriting and titles, eval judge
ANTHROPIC_API_KEY=...         # answer writer, query rewrite, relevance check (without it, answers come from the fallback)

# apps/web/.env
VITE_SUPABASE_URL=...
VITE_SUPABASE_PUBLISHABLE_KEY=...
VITE_API_URL=http://localhost:8000
```

To fill the exercise library and the guest demo's sample data (both need the service-role key in `apps/api/.env`):

```bash
cd apps/api
python -m scripts.seed_exercises        # the 386-exercise library and muscle mappings
python -m scripts.seed_demo_workouts    # the demo athlete's 12 weeks, plus the routines guests start with
```

```bash
# from the repo root, runs frontend and backend together
pnpm dev
```

Tests:

```bash
cd apps/api && pytest -m "not eval"     # offline API tests (the eval suite makes paid calls)
cd apps/web && pnpm test                # web unit tests (Vitest)
```

Loading the paper corpus is a separate step: the ingestion scripts are in `apps/api/scripts/` (`ingest_paper.py` for one PDF, `ingest_batch.py` for a manifest). To run the eval, see "Running the v3 eval" in the protocol. In short:

```bash
cd apps/api
# answers for the 100 questions, then the judge (eval-only half-price Gemini tier)
python -m scripts.capture_rag_fixture --output results/my_fixture.json --concurrency 8
GEMINI_SERVICE_TIER=flex python -m scripts.evaluate_rag --from-fixture results/my_fixture.json --metrics generation --output results/my_run.json
# compare two runs question by question
python -m scripts.evaluate_rag --compare results/run_v3_relcheck_hydrogen.json results/my_run.json
```
