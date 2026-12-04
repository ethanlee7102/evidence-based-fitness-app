"""Verify paper candidates against authoritative sources, then (optionally) download PDFs.

Input: a JSON file with {"candidates": [...]} as produced by the corpus-expansion search
(fields: title, authors_short, year, journal, doi, pmcid, source, pdf_url, license, ...).

For PMC candidates the license / retraction / DOI come from PMC's open-access dataset on
AWS (s3://pmc-oa-opendata, public, no auth) — NOT from what the search step claimed.
Publisher and Europe PMC PDF links block scripted downloads (403); the AWS bucket does not.

Checks (each candidate gets status "ok" or "reject" plus reasons, and "flag" notes):
  - PMC: listed in the open-access bucket; license_code in the accepted set; not retracted;
    DOI in the bucket metadata matches the claimed DOI (warn on mismatch)
  - not already in the corpus (DOI or normalized title vs results/coverage/corpus_index.json)
  - journal not on the reject list
  - NC licenses / preprints / non-PMC sources are flagged for the user's review list

Usage:
    python -m scripts.verify_candidates --input results/coverage/batch1_candidates.json \
        --output results/coverage/batch1_verified.json
    # after the list is approved:
    python -m scripts.verify_candidates --input results/coverage/batch1_verified.json \
        --output results/coverage/batch1_verified.json --download --only-ok
"""

import argparse
import json
import re
import time
from pathlib import Path

import httpx

BUCKET = "https://pmc-oa-opendata.s3.amazonaws.com"
PAPERS_DIR = Path("papers")
CORPUS_INDEX = Path("results/coverage/corpus_index.json")

# PMC license_code -> our papers.license value
LICENSE_MAP = {
    "CC BY": "CC-BY", "CC0": "CC0", "CC BY-SA": "CC-BY-SA", "CC BY-ND": "CC-BY-ND",
    "CC BY-NC": "CC-BY-NC", "CC BY-NC-SA": "CC-BY-NC-SA", "CC BY-NC-ND": "CC-BY-NC-ND",
}
COMMERCIAL_OK = {"CC-BY", "CC0", "CC-BY-SA", "CC-BY-ND"}
REJECT_JOURNALS = [r"environmental research and public health", r"\bcureus\b"]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _norm_doi(d: str) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (d or "").strip().lower())


def _pmc_lookup(client: httpx.Client, pmcid: str) -> dict | None:
    """Return the bucket JSON metadata for the latest version of pmcid, or None."""
    r = client.get(f"{BUCKET}/", params={"list-type": "2", "prefix": f"{pmcid}."})
    r.raise_for_status()
    keys = re.findall(r"<Key>([^<]+\.json)</Key>", r.text)
    if not keys:
        return None
    # pick highest version, e.g. PMC123.2/PMC123.2.json over PMC123.1/...
    key = max(keys, key=lambda k: int(re.search(r"\.(\d+)/", k).group(1)))
    meta = client.get(f"{BUCKET}/{key}").json()
    meta["_json_key"] = key
    return meta


def verify(cands: list[dict]) -> list[dict]:
    index = json.loads(CORPUS_INDEX.read_text())
    corpus_dois = {_norm_doi(p["doi"]) for p in index if p.get("doi")}
    corpus_titles = {_norm(p["title"]) for p in index}

    out = []
    with httpx.Client(timeout=30.0) as client:
        for c in cands:
            reasons, flags = [], []
            doi = _norm_doi(c.get("doi"))
            if (doi and doi in corpus_dois) or _norm(c["title"]) in corpus_titles:
                reasons.append("already in corpus")
            if any(re.search(p, c.get("journal") or "", re.I) for p in REJECT_JOURNALS):
                reasons.append(f"rejected journal: {c.get('journal')}")

            v = {}
            if c.get("source") == "pmc":
                pmcid = (c.get("pmcid") or "").strip().upper()
                if not re.fullmatch(r"PMC\d+", pmcid):
                    reasons.append(f"bad pmcid {pmcid!r}")
                else:
                    meta = _pmc_lookup(client, pmcid)
                    time.sleep(0.1)
                    if meta is None:
                        reasons.append("not in PMC open-access dataset")
                    else:
                        lic = LICENSE_MAP.get(meta.get("license_code") or "")
                        v = {
                            "pmc_license_code": meta.get("license_code"),
                            "license_verified": lic,
                            "is_retracted": meta.get("is_retracted"),
                            "pmc_doi": meta.get("doi"),
                            "pmc_citation": meta.get("citation"),
                            "pmc_title": meta.get("title"),
                            "pdf_s3": (meta.get("pdf_url") or "").split("?")[0],
                        }
                        if meta.get("is_retracted"):
                            reasons.append("RETRACTED")
                        if lic is None:
                            reasons.append(f"unaccepted license {meta.get('license_code')!r}")
                        elif lic not in COMMERCIAL_OK:
                            flags.append(f"non-commercial license {lic}: {c.get('flag_reason') or 'no reason given'}")
                        if lic and c.get("license") and lic != c["license"]:
                            flags.append(f"search claimed {c['license']}, PMC says {lic}")
                        if not v["pdf_s3"]:
                            reasons.append("no PDF in PMC dataset")
                        if doi and meta.get("doi") and _norm_doi(meta["doi"]) != doi:
                            flags.append(f"DOI mismatch: claimed {doi}, PMC {meta['doi']}")
                        if _norm(meta.get("title", ""))[:40] != _norm(c["title"])[:40]:
                            flags.append(f"title differs: PMC has {meta.get('title')!r}")
            elif c.get("source") == "sportrxiv":
                flags.append("SportRxiv preprint (license must be confirmed on the preprint page)")
                if not c.get("pdf_url"):
                    reasons.append("no pdf_url for preprint")
            else:
                reasons.append(f"unknown source {c.get('source')!r}")

            if c.get("flag_reason") and not any("non-commercial" in f for f in flags):
                flags.append(c["flag_reason"])
            out.append({**c, **v, "status": "reject" if reasons else "ok", "reject_reasons": reasons, "flags": flags})
    return out


def _filename(c: dict) -> str:
    if c.get("source") == "pmc":
        return f"{c['pmcid'].upper()}.pdf"
    return f"sportrxiv-{_norm(c['authors_short'])[:20]}-{c['year']}.pdf"


def download(cands: list[dict]) -> None:
    PAPERS_DIR.mkdir(exist_ok=True)
    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        for c in cands:
            if c["status"] != "ok":
                continue
            dest = PAPERS_DIR / _filename(c)
            c["filename"] = dest.name
            if dest.exists() and dest.stat().st_size > 0:
                continue
            url = c["pdf_s3"].replace("s3://pmc-oa-opendata", BUCKET) if c.get("source") == "pmc" else c["pdf_url"]
            r = client.get(url)
            if r.status_code != 200 or not r.content.startswith(b"%PDF"):
                c["status"] = "reject"
                c["reject_reasons"].append(f"download failed ({r.status_code}, not a PDF)")
                continue
            dest.write_bytes(r.content)
            time.sleep(0.1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--download", action="store_true", help="download PDFs for ok candidates into papers/")
    ap.add_argument("--only-ok", action="store_true", help="skip re-verification; input is already verified")
    args = ap.parse_args()

    data = json.loads(args.input.read_text())
    cands = data["candidates"]
    if not args.only_ok:
        cands = verify(cands)
    if args.download:
        download(cands)
    data["candidates"] = cands
    args.output.write_text(json.dumps(data, indent=2))

    ok = [c for c in cands if c["status"] == "ok"]
    print(f"{len(ok)} ok / {len(cands) - len(ok)} rejected / {sum(1 for c in ok if c['flags'])} ok-but-flagged")
    for c in cands:
        if c["status"] != "ok":
            print(f"  REJECT {c['authors_short']} {c['year']}: {'; '.join(c['reject_reasons'])}")


if __name__ == "__main__":
    main()
