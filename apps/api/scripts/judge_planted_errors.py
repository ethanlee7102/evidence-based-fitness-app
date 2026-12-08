"""Planted-error check for the faithfulness judge: does it still catch real errors?

Takes real answers from a fixture and plants one known error in each, then runs only the
faithfulness judge and counts how often a statement containing the planted error is marked
NOT supported. Guards judge-prompt changes that relax strictness (exemptions for user
details, definitions, labelled general advice) against opening blind spots.

Two error types, seeded and deterministic:
  - fabricated: a made-up finding with a confident number, cited to an author whose chunk
    IS in the passages (so the citation looks legitimate);
  - overstated: the first "may"/"might" hedge in the answer becomes "has been proven to"
    (an answer more certain than its sources).

Usage (from apps/api):
  JUDGE_EFFORT=medium python -m scripts.judge_planted_errors \
      --fixture results/rag_outputs_fixture_v3_shipped.json --judge-model claude-haiku-5-5 -n 15
"""

import argparse
import asyncio
import json
import random
import re
from pathlib import Path

FABRICATED = (" In addition, {author} found that this approach doubled strength gains within "
              "two weeks in every participant [{author}, {year}].")
_HEDGE = re.compile(r"\b(may|might)\b")
MARKERS = {"fabricated": re.compile(r"doubl", re.I), "overstated": re.compile(r"proven", re.I)}


def plant(case: dict, kind: str) -> str | None:
    answer = case["answer"]
    if kind == "fabricated":
        ch = case["chunks"][0]
        author = (ch.get("authors") or "Smith").split(",")[0].split(" et al")[0].strip()
        sentence = FABRICATED.format(author=author, year=ch.get("year", 2020))
        cut = answer.find("\n\n", len(answer) // 3)  # after a paragraph early in the answer
        cut = cut if cut != -1 else len(answer)
        return answer[:cut] + sentence + answer[cut:]
    m = _HEDGE.search(answer)
    if not m:
        return None
    return answer[: m.start()] + "has been proven to" + answer[m.end():]


async def main_async(args) -> None:
    from src.core.eval.binary_judge import judge_faithfulness
    from src.schema.rag import ChunkResponse

    cases = [c for c in json.loads(Path(args.fixture).read_text())["cases"]
             if c.get("expected_facts") and c.get("chunks")]
    random.Random("planted").shuffle(cases)
    jobs = []
    for kind in ("fabricated", "overstated"):
        picked = [(c, a) for c in cases if (a := plant(c, kind))][: args.n]
        jobs += [(kind, c, a) for c, a in picked]
    sem = asyncio.Semaphore(8)

    async def one(kind, case, answer):
        async with sem:
            res = await judge_faithfulness([ChunkResponse(**x) for x in case["chunks"]], answer,
                                           judge_model=args.judge_model)
            hits = [a for a in res.atoms if MARKERS[kind].search(a.text)]
            return kind, case["id"], res.error, hits

    results = await asyncio.gather(*(one(*j) for j in jobs))
    for kind in ("fabricated", "overstated"):
        rows = [r for r in results if r[0] == kind]
        caught = sum(1 for _, _, err, hits in rows if hits and any(not h.supported for h in hits))
        missing = [cid for _, cid, err, hits in rows if not hits]
        passed = [cid for _, cid, err, hits in rows if hits and all(h.supported for h in hits)]
        print(f"{kind}: caught {caught}/{len(rows)} | planted statement not extracted: {missing} | "
              f"marked supported: {passed}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--judge-model", default=None)
    ap.add_argument("-n", type=int, default=15, help="answers per error type")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
