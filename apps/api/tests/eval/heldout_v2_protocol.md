# Held-out real-question set v2 — protocol (written 2026-12-03, before collection)

Goal: an out-of-sample eval set of questions real lifters would plausibly ask an evidence-based
fitness chatbot. v1 (r/Fitness Daily Simple Questions, 254 questions) skewed to general-population
posts, about 22% were cut mid-sentence at 600 characters, and many were not chatbot questions
(YouTube channel recommendations, polls of other people's numbers). v2 targets more serious
lifting communities and condenses long posts. Like v1, this set is never targeted by a corpus batch.

## Sources (window 2026-09-01 to 2026-12-03, via the Arctic Shift archive API)
| Source | Unit | Quota |
|---|---|---|
| r/naturalbodybuilding "Daily Discussion Thread … Beginner and Simple/Quick Questions" | top-level comment | 70 |
| r/weightroom "Daily Thread" | top-level comment | 50 |
| r/StrongerByScience self posts | title + body | 50 |
| r/bodybuilding "Daily Discussion Thread" | top-level comment | 40 |
| r/powerlifting "Weekly Dumb/Newb Question Thread" and "Every Third-Daily Thread" | top-level comment | 40 |

Stored per question: text, subreddit, thread date. No usernames, no links, no comment ids in the
final file. Candidates are shuffled with a fixed seed per source and screened in that order until the
quota is met.

## Screening (decided now; applied by Claude Sonnet agents, one per source, borderline calls spot-checked by hand)
Keep a candidate if it asks something an answer grounded in exercise-science or nutrition research
could address: training, programming, exercise selection, technique principles, hypertrophy, strength,
cardio, nutrition, supplements (legal), body composition, recovery, sleep, pain/injury management,
health conditions and exercise.

Drop if it is mainly:
1. a recommendation for media, people, products, brands, apps, coaches, or named programs;
2. a poll of other people's numbers or experiences ("what's your PR", "anyone else…") with no question
   research could answer;
3. a form check that needs a video/photo, or troubleshooting a specific named program or spreadsheet;
4. gear, gym etiquette or logistics, competition/federation rules, meet-day logistics;
5. performance-enhancing drugs (dosing, cycles);
6. a request for a personal diagnosis that needs an exam (pain *management* stays);
7. not a question, a rant, or unanswerable without missing context;
8. a near-duplicate of a question already kept.

## Condensing (deviation from v1, at the user's request)
People type shorter questions to a chatbot than to a forum. Posts over 280 characters, or with
backstory that does not change the answer, are condensed by the same agents under these rules:
- 1–3 sentences, first person, in the poster's own voice: keep their slang, abbreviations, casual tone
  and lowercase/typos style. Do not translate slang into technical terms or add terms they did not use.
- Keep details that change the answer: age, sex, training age, injury or condition, goal, the numbers
  the question is about.
- Keep at most two asks; if there are more, keep the main one.
- Do not add facts, assumptions or specificity that is not in the post.
Posts of 280 characters or fewer are kept verbatim (whitespace and URLs cleaned only).
The original text is stored next to the condensed text, so results can be reported on both.

## Labels (assigned in the same pass)
- `style`: `personal` (the ask depends on the poster's situation) or `direct` (a general question).
- `topic`: one of training, hypertrophy, strength, technique, nutrition, supplements, body_composition,
  recovery, cardio, injury_pain, health_population, other.

## Measurement
Same as v1: coverage probe, then the query-rewrite experiments (arms judged with all chunks of a
question in one judge call). Report on the condensed text (primary) and the original text (secondary).

## Outcome and deviations (recorded 2026-12-04, after screening)
- Screening by five Claude Sonnet agents (one per source, strict idx order). r/weightroom ran out at 33
  keeps (609 screened; the daily threads are mostly training logs) and r/bodybuilding at 27 (all 180
  screened). At the user's request the shortfall was filled from the next unscreened candidates, in order:
  +15 r/StrongerByScience, +10 r/powerlifting, +5 r/naturalbodybuilding.
- QA pass 1 (drops): an agent re-reviewed all 154 non-"not_question" drops; 9 were restored (mostly
  "poll" over-applied, plus a minor's question wrongly coded "peds").
- QA pass 2 (keeps): an agent restored the poster's capitalization on 82 condensed questions and fixed 6
  faithfulness errors against the original; an automatic check found no numbers absent from originals.
- 31 keeps were flagged as weak; 15 were dropped by user decision (shopping/gear, resource or program
  recommendations, meet target/goal setting, named-program troubleshooting, photo timing, water habits,
  mindset, preference polls). One cross-posted near-duplicate (embedding cosine 0.98) was dropped.
- Final: 243 questions in tests/eval/heldout_v2_questions.json (no target of exactly 250).
