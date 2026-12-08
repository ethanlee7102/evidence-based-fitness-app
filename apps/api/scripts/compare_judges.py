"""Compare two judges' verdicts on the SAME frozen answers (eval v3 reports).

Both reports must come from `evaluate_rag --from-fixture <same fixture>` with different
`--judge-model` / effort settings. Agreement is computed where both judges ruled on the
same unit:

  - coverage atoms (per expected fact: conveyed?; per uncovered ask: acknowledged?):
    raw agreement, Cohen's kappa, and which judge says yes more often;
  - faithfulness (claims are judge-generated, so only per-case scores compare):
    mean difference and Pearson r;
  - the answer-relevancy gate (pass/fail).

Writes a markdown sheet of disagreements (with both judges' reasoning) for reading by hand.

Usage (from apps/api):
  python -m scripts.compare_judges results/run_A.json results/run_B.json \
      --names hydrogen haiku-medium --sheet results/eval_v3/judges/hydrogen_vs_haiku-medium.md
"""

import argparse
import json
import math
from pathlib import Path


def _load(path: str) -> dict[str, dict]:
    return {r["id"]: r for r in json.loads(Path(path).read_text())["results"] if not r.get("error")}


def _atoms(r: dict, metric: str) -> list[dict]:
    md = (((r.get("v3") or {}).get("coverage") or {}).get(metric)) or {}
    return md.get("atoms") or [] if md.get("score") is not None else []


def _kappa(pairs: list[tuple[bool, bool]]) -> float | None:
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    pa, pb = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe == 1 else (po - pe) / (1 - pe)


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return None if sx == 0 or sy == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (sx * sy)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report_a")
    ap.add_argument("report_b")
    ap.add_argument("--names", nargs=2, default=["A", "B"])
    ap.add_argument("--sheet", help="write disagreements (markdown) here")
    args = ap.parse_args()
    na, nb = args.names
    a, b = _load(args.report_a), _load(args.report_b)
    shared = sorted(set(a) & set(b))
    print(f"{len(shared)} cases judged by both ({na} vs {nb})\n")

    sheet = [f"# Judge disagreements: {na} vs {nb}", ""]
    for metric, label in (("fact_coverage", "fact conveyed"), ("uncovered_ack", "uncovered ask acknowledged")):
        pairs, rows = [], []
        for cid in shared:
            xa, xb = _atoms(a[cid], metric), _atoms(b[cid], metric)
            if len(xa) != len(xb):
                continue
            for i, (ua, ub) in enumerate(zip(xa, xb, strict=True), 1):
                pairs.append((ua["supported"], ub["supported"]))
                if ua["supported"] != ub["supported"]:
                    rows.append((cid, i, ua, ub))
        if not pairs:
            continue
        agree = sum(x == y for x, y in pairs) / len(pairs)
        k = _kappa(pairs)
        yes_a, yes_b = sum(x for x, _ in pairs), sum(y for _, y in pairs)
        only_a = sum(x and not y for x, y in pairs)
        only_b = sum(y and not x for x, y in pairs)
        print(f"{label}: {len(pairs)} units | agreement {agree:.1%} | kappa {k:.2f}" if k is not None
              else f"{label}: {len(pairs)} units | agreement {agree:.1%}")
        print(f"   yes-rate {na} {yes_a / len(pairs):.1%} vs {nb} {yes_b / len(pairs):.1%} | "
              f"yes only by {na}: {only_a}, only by {nb}: {only_b}")
        sheet += [f"## {label} ({len(rows)} disagreements)", ""]
        for cid, i, ua, ub in rows:
            sheet += [f"### {cid} #{i}: {ua['text'][:300]}",
                      f"- **{na}: {'YES' if ua['supported'] else 'no'}** - {ua.get('reasoning', '')}",
                      f"- **{nb}: {'YES' if ub['supported'] else 'no'}** - {ub.get('reasoning', '')}", ""]

    fa, fb = [], []
    for cid in shared:
        sa = ((a[cid].get("scores") or {}).get("faithfulness") or {}).get("score")
        sb = ((b[cid].get("scores") or {}).get("faithfulness") or {}).get("score")
        if sa is not None and sb is not None:
            fa.append(sa)
            fb.append(sb)
    if fa:
        r = _pearson(fa, fb)
        print(f"\nfaithfulness (per case, n={len(fa)}): mean {na} {sum(fa) / len(fa):.3f} vs {nb} "
              f"{sum(fb) / len(fb):.3f}" + (f" | Pearson r {r:.2f}" if r is not None else ""))

    g = [(((a[c].get("scores") or {}).get("answer_relevancy") or {}).get("passed"),
          ((b[c].get("scores") or {}).get("answer_relevancy") or {}).get("passed")) for c in shared]
    g = [(x, y) for x, y in g if x is not None and y is not None]
    if g:
        print(f"answer-relevancy gate: agreement {sum(x == y for x, y in g) / len(g):.1%} (n={len(g)})")

    if args.sheet:
        Path(args.sheet).parent.mkdir(parents=True, exist_ok=True)
        Path(args.sheet).write_text("\n".join(sheet))
        print(f"\ndisagreements -> {args.sheet}")


if __name__ == "__main__":
    main()
