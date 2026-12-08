"""Error bars for eval scores (Miller 2024, "Adding Error Bars to Evals").

Pure functions, no dependencies. Three shapes cover every v3 metric:

  - `case_mean`          — one score per case (e.g. honest-refusal pass): mean +/- SE.
  - `clustered_proportion` — many binary units per case (facts, asks): the pooled
                           proportion with a standard error CLUSTERED BY CASE, since
                           units within one case are not independent (the same
                           retrieval serves all of a case's facts). A plain binomial
                           SE over facts would understate the uncertainty.
  - `paired_diff`        — two configurations on the same cases: mean per-case
                           difference +/- SE, which is far tighter than comparing two
                           independent means when cases vary a lot in difficulty.
"""

import math
from dataclasses import asdict, dataclass


@dataclass
class Estimate:
    value: float | None   # mean / proportion; None when there is no data
    se: float | None      # standard error; None when it can't be estimated (n < 2)
    n: int                # units (cases, or facts/asks for a clustered proportion)
    n_clusters: int       # cases contributing (== n for a case-level mean)

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("value", "se"):
            if d[k] is not None:
                d[k] = round(d[k], 4)
        return d

    def fmt(self, pct: bool = True) -> str:
        if self.value is None:
            return "n/a"
        scale = 100 if pct else 1
        se = f" +/- {self.se * scale:.1f}" if self.se is not None else ""
        unit = "%" if pct else ""
        base = f"{self.value * scale:.1f}{unit}{se}"
        if self.n_clusters != self.n:
            return f"{base} (n={self.n} in {self.n_clusters} cases)"
        return f"{base} (n={self.n})"


def case_mean(values: list[float]) -> Estimate:
    """Mean of per-case scores with SE = sd / sqrt(n)."""
    n = len(values)
    if n == 0:
        return Estimate(None, None, 0, 0)
    m = sum(values) / n
    if n < 2:
        return Estimate(m, None, n, n)
    var = sum((v - m) ** 2 for v in values) / (n - 1)
    return Estimate(m, math.sqrt(var / n), n, n)


def clustered_proportion(clusters: list[tuple[int, int]]) -> Estimate:
    """Pooled proportion over clustered binary units with a cluster-robust SE.

    `clusters` holds (successes, units) per case; cases with 0 units are ignored.
    The estimate is the ratio sum(y_i) / sum(n_i) (each unit weighs the same), and
    its SE the standard cluster-robust (sandwich) form for a ratio estimator:

        SE = sqrt( G / (G - 1) * sum_i (y_i - p * n_i)^2 ) / sum_i n_i

    with G the number of non-empty clusters. With one unit per cluster this reduces
    to the usual sqrt(p(1-p)/(n-1)) form.
    """
    cl = [(y, n) for y, n in clusters if n > 0]
    g = len(cl)
    total = sum(n for _, n in cl)
    if total == 0:
        return Estimate(None, None, 0, 0)
    p = sum(y for y, _ in cl) / total
    if g < 2:
        return Estimate(p, None, total, g)
    ss = sum((y - p * n) ** 2 for y, n in cl)
    return Estimate(p, math.sqrt(g / (g - 1) * ss) / total, total, g)


@dataclass
class PairedDiff:
    diff: Estimate        # mean of (b - a) per case
    wins: int             # cases where b > a
    losses: int           # cases where b < a
    ties: int

    def to_dict(self) -> dict:
        return {"diff": self.diff.to_dict(), "wins": self.wins,
                "losses": self.losses, "ties": self.ties}


def paired_diff(a: dict[str, float], b: dict[str, float]) -> PairedDiff:
    """Per-case paired comparison of two runs on the same cases (b minus a).

    Only cases scored in both runs count; a positive diff means `b` is better.
    """
    shared = sorted(set(a) & set(b))
    diffs = [b[k] - a[k] for k in shared]
    return PairedDiff(
        diff=case_mean(diffs),
        wins=sum(d > 0 for d in diffs),
        losses=sum(d < 0 for d in diffs),
        ties=sum(d == 0 for d in diffs),
    )
