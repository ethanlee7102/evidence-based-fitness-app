"""Cheap answer-prompt trials on frozen retrieval (eval v3).

Regenerates answers for a subset of v3 cases from a fixture's SAVED passages with a given
system prompt, then runs only the answer-coverage judge (facts conveyed + uncovered asks
acknowledged). Retrieval is not re-run, so the prompt is the only thing that changes:
~$0.035 per case instead of a full ~$7 run.

Usage (from apps/api, venv):
  # 1. split v3 into tuning half A / held-out half B (once; stratified by stratum)
  python -m scripts.prompt_trial split
  # 2. choose trial cases on half A: failures of a run + controls
  python -m scripts.prompt_trial select --report results/run_v3_k10cap3.json --controls 10
  # 3. run a prompt (omit --system to use the production SYSTEM_PROMPT = noise check)
  python -m scripts.prompt_trial run --fixture results/rag_outputs_fixture_v3_k10cap3.json \
      --system results/eval_v3/prompt_trials/v1_system.txt --name v1
  # 4. compare trials against the original run
  python -m scripts.prompt_trial compare --report results/run_v3_k10cap3.json current v1

Half B is never used here: it is the held-out confirmation set (protocol, tuning rule).
"""

import argparse
import asyncio
import json
import logging
import random
from pathlib import Path

# INFO so llm_provider logs token counts per call (actual cost is computed from the log).
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

TRIALS = Path("results/eval_v3/prompt_trials")
SPLIT = Path("results/eval_v3/split.json")
DATASET = Path("tests/eval/test_dataset_v3.json")
SEED = "v3-split"

# Answer writer for `run`. Default: the production writer (config.LLM_MODEL at LLM_EFFORT /
# LLM_THINKING_LEVEL), called directly with no fallback so a trial never mixes writers.
# A claude-* model is called through anthropic_provider (no temperature: current Claude
# models reject sampling parameters; `effort` controls thinking).
WRITER: dict = {"model": None, "effort": None}
_CLAUDE_MAX_TOKENS = 16000  # thinking + answer share it (production: _RAG_MAX_TOKENS = 16384;
                            # kept at 16000 so earlier trial runs stay comparable)


def cmd_split(_args) -> None:
    """Stratified 50/50 split of the 100 v3 cases (seeded; stable)."""
    cases = json.loads(DATASET.read_text())
    a, b = [], []
    for st in sorted({c["stratum"] for c in cases}):
        ids = sorted(c["id"] for c in cases if c["stratum"] == st)
        random.Random(f"{SEED}-{st}").shuffle(ids)
        half = (len(ids) + (len(a) <= len(b))) // 2  # alternate who gets the odd one
        a += ids[:half]
        b += ids[half:]
    SPLIT.write_text(json.dumps({"A": sorted(a), "B": sorted(b)}, indent=1))
    by = {c["id"]: c["stratum"] for c in cases}
    for name, ids in (("A", a), ("B", b)):
        counts = {st: sum(by[i] == st for i in ids) for st in sorted(set(by.values()))}
        print(f"half {name}: {len(ids)} cases {counts}")


def _ack(r: dict) -> tuple[int, int] | None:
    md = ((r.get("v3") or {}).get("coverage") or {}).get("uncovered_ack")
    return (md["supported"], md["total"]) if md and md.get("score") is not None else None


def cmd_select(args) -> None:
    """Half-A trial set: every case that missed an uncovered ask in the report, plus controls
    (cases that acknowledged all theirs, and cases with no uncovered asks, to catch over-disclaiming)."""
    half_a = set(json.loads(SPLIT.read_text())["A"])
    results = [r for r in json.loads(Path(args.report).read_text())["results"]
               if r["id"] in half_a and not r.get("error")]
    fails = [r["id"] for r in results if (u := _ack(r)) and u[0] < u[1]]
    passes = sorted(r["id"] for r in results if (u := _ack(r)) and u[0] == u[1])
    no_asks = sorted(r["id"] for r in results if _ack(r) is None)
    rng = random.Random(f"{SEED}-controls")
    n_pass = min(len(passes), (args.controls + 1) // 2)
    controls = rng.sample(passes, n_pass) + rng.sample(no_asks, min(len(no_asks), args.controls - n_pass))
    TRIALS.mkdir(parents=True, exist_ok=True)
    out = {"report": args.report, "failures": sorted(fails), "controls": sorted(controls)}
    (TRIALS / "trial_set.json").write_text(json.dumps(out, indent=1))
    print(f"half A: {len(fails)} failures + {len(controls)} controls "
          f"({n_pass} passing, {len(controls) - n_pass} without uncovered asks) -> {TRIALS}/trial_set.json")


async def _one(case: dict, entry: dict, system: str, sem: asyncio.Semaphore, faithfulness: bool,
               bottom_line: bool = False) -> dict:
    """One case, retried on transient errors (timeouts, 5xx) so one failure can't sink the run."""
    for attempt in range(3):
        try:
            return await _one_attempt(case, entry, system, sem, faithfulness, bottom_line)
        except Exception as e:  # noqa: BLE001 - network/provider errors: back off and retry
            if attempt == 2:
                raise
            logging.warning(f"[{case['id']}] {type(e).__name__}: {e} - retry {attempt + 1}")
            await asyncio.sleep(5 * (attempt + 1))
    raise AssertionError("unreachable")


async def _one_attempt(case: dict, entry: dict, system: str, sem: asyncio.Semaphore,
                       faithfulness: bool, bottom_line: bool = False) -> dict:
    from src.core.eval.binary_judge import judge_coverage, judge_faithfulness
    from src.core.eval.gold import fact_texts
    from src.core.llm_provider import generate
    from src.core.rag_pipeline import _RAG_MAX_TOKENS, build_rag_prompt
    from src.core.writer import GEMINI_TEMPERATURE
    from src.schema.rag import ChunkResponse

    async with sem:
        chunks = [ChunkResponse(**c) for c in entry["chunks"]]
        prompt = build_rag_prompt(case["question"], chunks)
        if (WRITER["model"] or "").startswith("claude-"):
            from src.core import anthropic_provider

            answer = await anthropic_provider.generate(
                prompt=prompt, system=system, max_tokens=_CLAUDE_MAX_TOKENS,
                model=WRITER["model"], effort=WRITER["effort"])
        else:
            answer = await generate(prompt=prompt, system=system,
                                    temperature=GEMINI_TEMPERATURE, max_tokens=_RAG_MAX_TOKENS,
                                    thinking_level=WRITER["thinking_level"], model=WRITER["model"])
        cov = await judge_coverage(case["question"], fact_texts(case["expected_facts"]),
                                   case.get("uncovered_asks") or [], answer)
        row = {"id": case["id"], "stratum": case["stratum"], "answer": answer,
               "coverage": cov.to_dict() if cov else {}}
        if faithfulness and case["expected_facts"]:  # same scope as the runner (answerable cases)
            row["faithfulness"] = (await judge_faithfulness(chunks, answer)).to_dict()
        if bottom_line:
            # What a reader who never expands the details gets: judge the bottom line alone.
            from src.core.bottom_line import split_bottom_line

            split = split_bottom_line(answer)
            row["bottom_line"] = split.bottom_line
            row["split_ok"] = bool(split.bottom_line and split.details)
            if split.bottom_line:
                bl_cov = await judge_coverage(case["question"], fact_texts(case["expected_facts"]),
                                              case.get("uncovered_asks") or [], split.bottom_line)
                row["bottom_line_coverage"] = bl_cov.to_dict() if bl_cov else {}
        return row


def cmd_run(args) -> None:
    from src.core.rag_pipeline import SYSTEM_PROMPT
    from src.utils.config import config

    model = args.writer_model or config.LLM_MODEL
    claude = model.startswith("claude-")
    WRITER.update(model=model,
                  effort=args.writer_effort or (config.LLM_EFFORT or None if claude else None),
                  thinking_level=None if claude else config.LLM_THINKING_LEVEL)

    system = Path(args.system).read_text().strip() if args.system else SYSTEM_PROMPT
    if args.half:
        ids = json.loads(SPLIT.read_text())[args.half]
    else:
        trial = json.loads((TRIALS / "trial_set.json").read_text())
        ids = trial["failures"] + trial["controls"]
    cases = {c["id"]: c for c in json.loads(DATASET.read_text())}
    fixture = {c["id"]: c for c in json.loads(Path(args.fixture).read_text())["cases"]}
    sem = asyncio.Semaphore(args.concurrency)
    path = TRIALS / f"{args.name}.json"
    # Resume: keep finished cases from an earlier, interrupted run with the same name and prompt.
    done: dict[str, dict] = {}
    if path.exists():
        prev = json.loads(path.read_text())
        if prev.get("system") != system or prev.get("writer", WRITER) != WRITER:
            raise SystemExit(f"{path} exists with a different prompt or writer "
                             f"({prev.get('writer')}); use a new --name")
        done = {r["id"]: r for r in prev["results"]}

    def save() -> None:
        rows = [done[i] for i in ids if i in done]
        out = {"name": args.name, "fixture": args.fixture, "system": system,
               "writer": {**WRITER}, "results": rows}
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False))

    async def run_one(i: str) -> None:
        done[i] = await _one(cases[i], fixture[i], system, sem, args.faithfulness, args.bottom_line)
        save()  # checkpoint after every case

    todo = [i for i in ids if i not in done]
    print(f"{len(done)} cases already done, {len(todo)} to run")

    async def main() -> list:
        return await asyncio.gather(*(run_one(i) for i in todo), return_exceptions=True)

    errors = [(i, e) for i, e in zip(todo, asyncio.run(main()), strict=True) if isinstance(e, BaseException)]
    save()
    print(f"{len(done)}/{len(ids)} cases -> {path}")
    if errors:
        raise SystemExit(f"{len(errors)} cases failed after retries (rerun to resume): "
                         + ", ".join(f"{i} ({type(e).__name__})" for i, e in errors))


def cmd_rejudge(args) -> None:
    """Re-judge an existing trial's answers with another judge (no regeneration): writes
    <name>.json with the same answers and the new judge's coverage + faithfulness."""
    from src.core.eval.binary_judge import judge_coverage, judge_faithfulness
    from src.core.eval.gold import fact_texts
    from src.schema.rag import ChunkResponse

    src = json.loads((TRIALS / f"{args.source}.json").read_text())
    cases = {c["id"]: c for c in json.loads(DATASET.read_text())}
    fixture = {c["id"]: c for c in json.loads(Path(src["fixture"]).read_text())["cases"]}
    path = TRIALS / f"{args.name}.json"
    done = {}
    if path.exists():
        prev = json.loads(path.read_text())
        if prev.get("judge_model") != args.judge_model or prev.get("rejudged_from") != args.source:
            raise SystemExit(f"{path} exists for judge {prev.get('judge_model')} on "
                             f"{prev.get('rejudged_from')}; use a new --name")
        done = {r["id"]: r for r in prev["results"]}
    sem = asyncio.Semaphore(args.concurrency)

    def save() -> None:
        rows = [done[r["id"]] for r in src["results"] if r["id"] in done]
        path.write_text(json.dumps({**{k: v for k, v in src.items() if k != "results"},
                                    "name": args.name, "judge_model": args.judge_model,
                                    "rejudged_from": args.source, "results": rows},
                                   indent=1, ensure_ascii=False))

    async def one(r: dict) -> None:
        case = cases[r["id"]]
        for attempt in range(3):
            try:
                async with sem:
                    cov = await judge_coverage(case["question"], fact_texts(case["expected_facts"]),
                                               case.get("uncovered_asks") or [], r["answer"],
                                               judge_model=args.judge_model)
                    row = {**{k: v for k, v in r.items() if k not in ("coverage", "faithfulness")},
                           "coverage": cov.to_dict() if cov else {}}
                    if "faithfulness" in r:
                        chunks = [ChunkResponse(**c) for c in fixture[r["id"]]["chunks"]]
                        row["faithfulness"] = (await judge_faithfulness(
                            chunks, r["answer"], judge_model=args.judge_model)).to_dict()
                break
            except Exception as e:  # noqa: BLE001 - provider errors: back off and retry
                if attempt == 2:
                    raise
                logging.warning(f"[{r['id']}] {type(e).__name__}: {e} - retry {attempt + 1}")
                await asyncio.sleep(10 * (attempt + 1))
        done[r["id"]] = row
        save()

    todo = [r for r in src["results"] if r["id"] not in done]
    print(f"{len(done)} already judged, {len(todo)} to judge with {args.judge_model}")

    async def main() -> list:
        return await asyncio.gather(*(one(r) for r in todo), return_exceptions=True)

    errors = [e for e in asyncio.run(main()) if isinstance(e, BaseException)]
    save()
    print(f"{len(done)}/{len(src['results'])} -> {path}")
    if errors:
        raise SystemExit(f"{len(errors)} cases failed (rerun to resume)")


def _units(cov: dict, key: str) -> tuple[int, int] | None:
    md = cov.get(key)
    return (md["supported"], md["total"]) if md and md.get("score") is not None else None


def cmd_confirm(args) -> None:
    """Held-out comparison on one split half: full runs (reports) vs a trial, same metrics, by stratum.
    Uniform scoring as in report_v3: answer_score pools facts conveyed + uncovered asks acknowledged."""
    from src.core.eval.stats import case_mean, clustered_proportion

    ids = set(json.loads(SPLIT.read_text())[args.half])
    strata = {c["id"]: c["stratum"] for c in json.loads(DATASET.read_text())}
    runs: dict[str, dict[str, dict]] = {}
    for path in args.reports:
        runs[Path(path).stem] = {
            r["id"]: {"coverage": (r.get("v3") or {}).get("coverage") or {},
                      "faithfulness": (r.get("scores") or {}).get("faithfulness")}
            for r in json.loads(Path(path).read_text())["results"] if r["id"] in ids and not r.get("error")}
    t = json.loads((TRIALS / f"{args.trial}.json").read_text())
    runs[args.trial] = {r["id"]: r for r in t["results"] if r["id"] in ids}

    def units(row: dict, metric: str):
        cov = row.get("coverage") or {}
        if metric == "faithfulness":
            md = row.get("faithfulness")
            return (md["supported"], md["total"]) if md and md.get("score") is not None else None
        if metric == "answer_score":
            parts = [u for k in ("fact_coverage", "uncovered_ack") if k in cov and (u := _units(cov, k))]
            if not parts or len(parts) != sum(k in cov for k in ("fact_coverage", "uncovered_ack")):
                return None
            return sum(p[0] for p in parts), sum(p[1] for p in parts)
        return _units(cov, metric)

    groups = {"all": ids} | {st: {i for i in ids if strata[i] == st} for st in sorted(set(strata.values()))}
    for metric in ("answer_score", "fact_coverage", "uncovered_ack", "faithfulness"):
        print(f"\n{metric}")
        for g, gids in groups.items():
            cells = []
            for name, rows in runs.items():
                e = clustered_proportion([u for i in gids if i in rows and (u := units(rows[i], metric))])
                if e.value is not None:
                    cells.append(f"{name}: {e.fmt()}")
            if cells:
                print(f"  {g:16s} " + " | ".join(cells))
    print("\nhonest_refusal (no_study_answer: every uncovered ask acknowledged)")
    for name, rows in runs.items():
        vals = [float(u[0] == u[1]) for i in ids if strata[i] == "no_study_answer" and i in rows
                and (u := units(rows[i], "uncovered_ack"))]
        print(f"  {name}: {case_mean(vals).fmt()}")


def cmd_compare(args) -> None:
    from src.core.eval.stats import clustered_proportion

    trial = json.loads((TRIALS / "trial_set.json").read_text())
    groups = {"failures": set(trial["failures"]), "controls": set(trial["controls"])}
    orig = {r["id"]: {**((r.get("v3") or {}).get("coverage") or {}),
                      "faithfulness": (r.get("scores") or {}).get("faithfulness")}
            for r in json.loads(Path(args.report).read_text())["results"]}
    runs = {"original run": orig}
    for name in args.names:
        runs[name] = {r["id"]: {**r["coverage"], "faithfulness": r.get("faithfulness")}
                      for r in json.loads((TRIALS / f"{name}.json").read_text())["results"]}
    for metric in ("uncovered_ack", "fact_coverage", "faithfulness"):
        print(f"\n{metric}")
        for g, ids in groups.items():
            cells = []
            for name, cov in runs.items():
                e = clustered_proportion([u for i in ids if (u := _units(cov.get(i, {}), metric))])
                cells.append(f"{name}: {e.fmt()}" if e.value is not None else f"{name}: n/a")
            print(f"  {g:9s} " + " | ".join(cells))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("split")
    s = sub.add_parser("select")
    s.add_argument("--report", required=True)
    s.add_argument("--controls", type=int, default=10)
    r = sub.add_parser("run")
    r.add_argument("--fixture", required=True)
    r.add_argument("--system", help="system-prompt file (default: production SYSTEM_PROMPT)")
    r.add_argument("--name", required=True)
    r.add_argument("--concurrency", type=int, default=4)
    r.add_argument("--half", choices=["A", "B"], help="run on a whole split half instead of the trial set")
    r.add_argument("--faithfulness", action="store_true", help="also judge faithfulness (+1 call per case)")
    r.add_argument("--bottom-line", action="store_true",
                   help="split off the answer's 'Bottom line:' paragraph and judge it alone (+1 call)")
    r.add_argument("--writer-model", help="answer writer (default: config.LLM_MODEL); claude-* via Anthropic")
    r.add_argument("--writer-effort", help="effort for a claude-* writer (low/medium/high; default config.LLM_EFFORT)")
    rj = sub.add_parser("rejudge")
    rj.add_argument("--source", required=True, help="trial name whose answers to re-judge")
    rj.add_argument("--name", required=True)
    rj.add_argument("--judge-model", required=True)
    rj.add_argument("--concurrency", type=int, default=4)
    cf = sub.add_parser("confirm", help="held-out comparison of full runs vs a trial on one half")
    cf.add_argument("--half", choices=["A", "B"], default="B")
    cf.add_argument("--reports", nargs="+", required=True)
    cf.add_argument("--trial", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--report", required=True)
    c.add_argument("names", nargs="+")
    args = ap.parse_args()
    {"split": cmd_split, "select": cmd_select, "run": cmd_run, "compare": cmd_compare,
     "confirm": cmd_confirm, "rejudge": cmd_rejudge}[args.cmd](args)


if __name__ == "__main__":
    main()
