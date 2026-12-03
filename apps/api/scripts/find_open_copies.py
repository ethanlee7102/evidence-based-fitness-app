"""Find Creative-Commons-licensed copies of papers OUTSIDE the PMC open-access dataset.

For each title (optionally with year), queries OpenAlex — which tracks every known copy
of a work (publisher, repositories, preprint servers) with its license — and reports any
location carrying a CC license, plus its PDF/landing URL. Then double-checks the
publisher-version license against Crossref when a DOI is known.

Used for "not ingestible" landmark papers: some are CC BY at the publisher (or have a
CC BY preprint) but simply aren't in PMC's open-access bucket.

Usage:
    python -m scripts.find_open_copies --input results/coverage/batch1_verified.json \
        --output results/coverage/batch1_open_copies.json
Input: JSON with "not_ingestible": [{title, authors_short, year, ...}] (or a plain list).
"""

import argparse
import json
import re
import time
from pathlib import Path

import httpx

from src.utils.config import config

OPENALEX = "https://api.openalex.org/works"
CROSSREF = "https://api.crossref.org/works/"
UA = {"User-Agent": "corpus-license-check/1.0"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _crossref_license(client: httpx.Client, doi: str) -> list[str]:
    for attempt in range(3):
        r = client.get(CROSSREF + doi, headers=UA)
        if r.status_code == 200:
            return [lic["URL"] for lic in r.json()["message"].get("license", []) if "creativecommons" in lic["URL"]]
        if r.status_code == 404:
            return []
        time.sleep(2 * (attempt + 1))
    return ["<crossref unavailable>"]


def _openalex_search(client: httpx.Client, title: str) -> httpx.Response:
    """OpenAlex search with backoff on 429 (it rate-limits bursts)."""
    for attempt in range(6):
        params = {"search": title, "per-page": 5}
        if config.OPENALEX_API_KEY:
            params["api_key"] = config.OPENALEX_API_KEY
        r = client.get(OPENALEX, params=params, headers=UA)
        if r.status_code != 429:
            r.raise_for_status()
            return r
        wait = float(r.headers.get("Retry-After") or 0) or 5 * 2**attempt
        if wait > 300:
            # Keyless OpenAlex calls share a DAILY budget per IP; once it is spent the
            # Retry-After is hours (until midnight UTC). Fail loudly instead of sleeping.
            raise RuntimeError(f"OpenAlex budget exhausted (Retry-After {wait:.0f}s): {r.text[:200]}")
        time.sleep(wait)
    r.raise_for_status()
    return r


def lookup(client: httpx.Client, item: dict) -> dict:
    r = _openalex_search(client, item["title"])
    hits = r.json().get("results", [])
    want = _norm(item["title"])[:50]
    work = next((h for h in hits if _norm(h.get("title") or "")[:50] == want), None)
    if work is None:
        return {**item, "openalex": "no title match"}
    cc_locs = []
    for loc in work.get("locations") or []:
        lic = (loc.get("license") or "").lower()
        if lic.startswith("cc"):
            src = (loc.get("source") or {}).get("display_name")
            cc_locs.append({"license": lic, "version": loc.get("version"), "source": src,
                            "pdf_url": loc.get("pdf_url"), "landing": loc.get("landing_page_url")})
    doi = (work.get("doi") or "").replace("https://doi.org/", "")
    out = {**item, "doi": doi, "openalex_id": work["id"], "oa_status": work.get("open_access", {}).get("oa_status"),
           "cc_locations": cc_locs}
    if doi:
        out["crossref_cc"] = _crossref_license(client, doi)
        time.sleep(1.0)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    data = json.loads(args.input.read_text())
    items = data["not_ingestible"] if isinstance(data, dict) else data

    seen, uniq = set(), []
    for it in items:
        k = _norm(it["title"])[:50]
        if k not in seen:
            seen.add(k)
            uniq.append(it)

    results = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for it in uniq:
            try:
                results.append(lookup(client, it))
            except httpx.HTTPError as e:
                results.append({**it, "openalex": f"error {e}"})
            time.sleep(0.2)
    args.output.write_text(json.dumps(results, indent=2))

    usable = [r for r in results if r.get("cc_locations") or any("creativecommons" in u for u in r.get("crossref_cc", []))]
    print(f"{len(uniq)} unique papers checked; {len(usable)} have a CC-licensed copy somewhere")
    for r in usable:
        locs = "; ".join(f"{loc['license']} {loc['version'] or ''} @ {loc['source']}" for loc in r.get("cc_locations", []))
        print(f"  {r['authors_short']} {r['year']}: {locs or ''} crossref={r.get('crossref_cc')}")


if __name__ == "__main__":
    main()
