"""Gold-chunk retrieval metrics for the v3 answer eval (deterministic, no LLM).

Every expected fact in a v3 case lists the corpus chunks that state it
(`supporting_chunk_ids`), so retrieval can be scored by id lookup instead of a judge:

  - gold hit@5   — a supporting chunk is in the final top-k the generator saw.
  - in-pool      — a supporting chunk is in the reranker's candidate pool (~150). A
                   fact missed at top-k but in the pool is a RANKING gap; one not in
                   the pool is a RECALL gap.

In-pool over all gold is circular: the gold was partly found by reading the
production pool, so those chunks are in "the pool" by construction. The honest
version (`in_pool_indep`) counts only gold reachable WITHOUT the production pool
(`independent_chunk_ids`, precomputed by replaying the annotators' own searches:
`python -m scripts.build_eval_v3 gold-sources`). Facts with no independent gold
are left out of it. The all-gold number is still reported, labelled as an upper bound.

Hole filling: a top-k chunk that is neither gold nor a chunk a verifier rejected
(`rejected_chunk_ids`) was never judged for the case; those are listed so they can
be judged and, if they support a fact, added to the gold (BEIR post-hoc judgments).
"""

from dataclasses import asdict, dataclass, field


def fact_texts(expected_facts: list | None) -> list[str]:
    """Fact strings from either dataset format (v1: str; v3: {"fact": ...})."""
    return [f["fact"] if isinstance(f, dict) else f for f in expected_facts or []]


def has_gold(case: dict) -> bool:
    """True if the case carries v3 gold chunks (any fact is a dict with ids)."""
    return any(
        isinstance(f, dict) and f.get("supporting_chunk_ids")
        for f in case.get("expected_facts") or []
    )


@dataclass
class FactGold:
    hit: bool                    # a supporting chunk is in the final top-k
    in_pool: bool | None         # ... in the candidate pool (None: no pool recorded)
    in_pool_indep: bool | None   # ... counting independent gold only (None: n/a)


@dataclass
class CaseGold:
    facts: list[FactGold] = field(default_factory=list)
    top_k: int = 0
    top_gold: int = 0            # top-k chunks that are gold for some fact
    unjudged_top: list[str] = field(default_factory=list)  # hole-filling candidates
    pool_size: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def case_gold(case: dict, top_ids: list[str], pool_ids: list[str] | None) -> CaseGold:
    """Gold metrics for one case given the run's final top-k and candidate-pool ids.

    `pool_ids` None/empty means the run recorded no pool (e.g. an old fixture): the
    in-pool fields are then None rather than False, so they drop out of aggregates.
    """
    top = set(top_ids)
    pool = set(pool_ids or [])
    facts: list[FactGold] = []
    all_gold: set[str] = set()
    for f in case.get("expected_facts") or []:
        if not isinstance(f, dict):
            continue
        gold = set(f.get("supporting_chunk_ids") or [])
        indep = set(f.get("independent_chunk_ids") or [])
        all_gold |= gold
        facts.append(FactGold(
            hit=bool(gold & top),
            in_pool=bool(gold & pool) if pool else None,
            in_pool_indep=bool(indep & pool) if (pool and indep) else None,
        ))
    judged = all_gold | set(case.get("rejected_chunk_ids") or [])
    return CaseGold(
        facts=facts,
        top_k=len(top_ids),
        top_gold=sum(cid in all_gold for cid in top_ids),
        unjudged_top=[cid for cid in top_ids if cid not in judged],
        pool_size=len(pool),
    )
