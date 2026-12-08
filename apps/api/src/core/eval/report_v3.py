"""v3 answer-eval aggregates: gold-chunk retrieval metrics + answer coverage, by stratum.

Reads the per-case `v3` blocks the runner writes (see `runner.py`, `gold.py`) and the
existing judge scores. Every number carries a standard error (`stats.py`): fact- and
ask-level proportions are clustered by case; case-level rates use the plain SE.

Uniform scoring (protocol, 2026-12-05): every case is scored on its expected facts AND
on acknowledging each of its `uncovered_asks`; `answer_score` pools both kinds of unit.
The stratum is a reporting label only. Metrics:

  answer_score     facts conveyed + uncovered asks acknowledged, over both  (headline)
  fact_coverage    expected facts the answer conveys
  uncovered_ack    uncovered asks the answer says research doesn't cover
  honest_refusal   no_study_answer cases whose every uncovered ask is acknowledged
  gold_hit         facts with a gold chunk in the final top-k
  in_pool_indep    facts with an independently found gold chunk in the candidate pool
  in_pool_all      same over all gold — an UPPER BOUND (gold was partly found in that pool)
  llm_recall       facts the recall judge finds in the top-k chunks (gold-free; with
                   gold_hit it shows how much the gold misses: see hole filling)
  unjudged_top     top-k chunks never judged for the case (hole-filling candidates)

Kept apart from `report.py`, which must stay free of package imports (the Ragas
runner loads it standalone).
"""

from src.core.eval.stats import Estimate, case_mean, clustered_proportion, paired_diff

STRATA = ("direct", "personal", "partial", "no_study_answer")


def _units(md: dict | None) -> tuple[int, int] | None:
    """(supported, total) from a scored-metric dict, or None if absent/errored."""
    if not md or md.get("score") is None:
        return None
    return md["supported"], md["total"]


def case_units(r: dict) -> dict[str, tuple[int, int] | None]:
    """Per-case (hits, units) for every clustered metric; None where it doesn't apply."""
    v3 = r.get("v3") or {}
    gold = v3.get("gold")
    cov = v3.get("coverage") or {}
    out: dict[str, tuple[int, int] | None] = {}

    if gold and gold["facts"]:
        facts = gold["facts"]
        out["gold_hit"] = (sum(f["hit"] for f in facts), len(facts))
        pool = [f["in_pool"] for f in facts if f["in_pool"] is not None]
        out["in_pool_all"] = (sum(pool), len(pool)) if pool else None
        ind = [f["in_pool_indep"] for f in facts if f["in_pool_indep"] is not None]
        out["in_pool_indep"] = (sum(ind), len(ind)) if ind else None
        out["unjudged_top"] = (len(gold["unjudged_top"]), gold["top_k"]) if gold["top_k"] else None

    fc, ua = _units(cov.get("fact_coverage")), _units(cov.get("uncovered_ack"))
    out["fact_coverage"], out["uncovered_ack"] = fc, ua
    # answer_score needs every part the case has: if one part errored, the case drops out.
    parts_expected = [k for k in ("fact_coverage", "uncovered_ack") if k in cov]
    parts = [p for p in (fc, ua) if p is not None]
    out["answer_score"] = (
        (sum(p[0] for p in parts), sum(p[1] for p in parts))
        if parts and len(parts) == len(parts_expected) else None
    )
    out["llm_recall"] = _units((r.get("scores") or {}).get("contextual_recall"))
    return out


CLUSTERED = ("answer_score", "fact_coverage", "uncovered_ack", "gold_hit", "in_pool_indep",
             "in_pool_all", "llm_recall", "unjudged_top")


def _group(results: list[dict]) -> dict:
    units = [case_units(r) for r in results]
    agg: dict[str, dict] = {
        m: clustered_proportion([u[m] for u in units if u.get(m)]).to_dict() for m in CLUSTERED
    }
    refusal = [
        float(u["uncovered_ack"][0] == u["uncovered_ack"][1])
        for r, u in zip(results, units, strict=True)
        if r.get("stratum") == "no_study_answer" and u.get("uncovered_ack")
    ]
    agg["honest_refusal"] = case_mean(refusal).to_dict()
    agg["n_cases"] = len(results)
    # Coverage-judge calls that errored (parse failed after retries): excluded above, so
    # surface the count - a judge that fails on many cases skews what is left.
    agg["coverage_errors"] = sorted({
        r["id"] for r in results
        for md in ((r.get("v3") or {}).get("coverage") or {}).values()
        if isinstance(md, dict) and md.get("score") is None
    })
    return agg


def hole_filling(results: list[dict]) -> list[dict]:
    """Cases whose top-k holds unjudged chunks, with the facts the recall judge found
    supported although no gold chunk was retrieved (the likeliest new gold)."""
    out = []
    for r in results:
        gold = (r.get("v3") or {}).get("gold")
        if not gold or not gold["unjudged_top"]:
            continue
        atoms = ((r.get("scores") or {}).get("contextual_recall") or {}).get("atoms") or []
        suspects = [
            i for i, (f, a) in enumerate(zip(gold["facts"], atoms, strict=False), 1)
            if a.get("supported") and not f["hit"]
        ]
        out.append({"id": r["id"], "unjudged_chunk_ids": gold["unjudged_top"],
                    "facts_supported_without_gold": suspects})
    return out


def compute_v3_aggregates(report: dict) -> dict:
    """Add `aggregate_v3` (overall + per stratum) and `hole_filling` to a report.

    No-op for a v1 report (no case has a `v3` block). Case-level errors are excluded.
    """
    results = [r for r in report["results"] if r.get("v3") and not r.get("error")]
    if not results:
        return report
    by = {"all": _group(results)}
    for st in STRATA:
        grp = [r for r in results if r.get("stratum") == st]
        if grp:
            by[st] = _group(grp)
    report["aggregate_v3"] = by
    report["hole_filling"] = hole_filling(results)
    return report


def regold(report: dict, dataset: list[dict]) -> dict:
    """Recompute every case's gold block against an updated answer key (no judge calls).

    Uses the run's recorded top-k and candidate-pool ids, so hole-filled gold can be
    re-scored on the same run; then recomputes the v3 aggregates.
    """
    from src.core.eval.gold import case_gold, has_gold

    cases = {c["id"]: c for c in dataset}
    for r in report["results"]:
        case, rag = cases.get(r["id"]), r.get("rag_result") or {}
        if not case or not has_gold(case) or not r.get("v3") or "chunk_ids" not in rag:
            continue
        r["v3"]["gold"] = case_gold(case, rag["chunk_ids"], rag.get("candidate_ids")).to_dict()
    report.setdefault("metadata", {})["regolded"] = True
    return compute_v3_aggregates(report)


def per_case_scores(report: dict, metric: str = "answer_score") -> dict[str, float]:
    """{case id: proportion} for one clustered metric, for paired comparisons."""
    out = {}
    for r in report["results"]:
        if r.get("error") or not r.get("v3"):
            continue
        u = case_units(r).get(metric)
        if u and u[1]:
            out[r["id"]] = u[0] / u[1]
    return out


def compare_v3(base: dict, new: dict, metrics: tuple[str, ...] = ("answer_score", "gold_hit",
               "in_pool_indep", "fact_coverage", "uncovered_ack")) -> dict:
    """Paired per-case differences (new minus base) on the cases both runs scored."""
    return {m: paired_diff(per_case_scores(base, m), per_case_scores(new, m)).to_dict()
            for m in metrics}


_LABELS = {
    "answer_score": "Answer score (facts + gaps)",
    "fact_coverage": "Fact coverage (answer)",
    "uncovered_ack": "Uncovered asks acknowledged",
    "honest_refusal": "Honest refusal (no_study)",
    "gold_hit": "Gold hit@k",
    "in_pool_indep": "In-pool (independent gold)",
    "in_pool_all": "In-pool (all gold, upper bnd)",
    "llm_recall": "LLM recall (top-k chunks)",
    "unjudged_top": "Unjudged share of top-k",
}


def print_v3_summary(report: dict) -> None:
    agg = report.get("aggregate_v3")
    if not agg:
        return
    print("V3 ANSWER EVAL (value +/- clustered SE; n units in cases)")
    for group, g in agg.items():
        errs = g.get("coverage_errors") or []
        note = f" | coverage judge ERRORED on {len(errs)} (excluded): {', '.join(errs[:8])}" if errs else ""
        print(f"\n  [{group}] {g['n_cases']} cases{note}")
        for m, label in _LABELS.items():
            e = Estimate(**g[m])
            if e.value is not None:
                print(f"    {label:32s} {e.fmt()}")
    holes = report.get("hole_filling") or []
    n_unjudged = sum(len(h["unjudged_chunk_ids"]) for h in holes)
    suspects = sum(len(h["facts_supported_without_gold"]) for h in holes)
    print(f"\n  Hole filling: {n_unjudged} unjudged top-k chunks in {len(holes)} cases; "
          f"{suspects} facts the recall judge found without a gold chunk (judge these next)\n")
