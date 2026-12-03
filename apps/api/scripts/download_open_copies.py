"""Download reviewed, Creative-Commons-licensed PDFs that live outside PMC's open-access bucket.

Only fetches what is listed in the input file (each entry was license-checked first via
scripts/find_open_copies.py against OpenAlex/Crossref), sends an honest User-Agent, and
keeps a file only if it is a real PDF. Publishers that refuse scripted access are reported
as FAIL — fetch those via the browser instead; never imitate a browser here.

Usage:
    python -m scripts.download_open_copies results/coverage/batch1b_downloads.json
Input: [{"filename": "x.pdf", "urls": ["https://...", ...], "license": "...", ...}, ...]
"""

import json
import sys
import time
from pathlib import Path

import httpx

PAPERS_DIR = Path("papers")
HEADERS = {"User-Agent": "evidence-based-fitness-corpus/1.0 (open-access PDF download; python-httpx)"}


def main() -> None:
    entries = json.loads(Path(sys.argv[1]).read_text())
    PAPERS_DIR.mkdir(exist_ok=True)
    ok = 0
    with httpx.Client(timeout=60.0, follow_redirects=True, headers=HEADERS) as client:
        for e in entries:
            dest = PAPERS_DIR / e["filename"]
            if dest.exists() and dest.read_bytes()[:4] == b"%PDF":
                print(f"HAVE {e['filename']}")
                ok += 1
                continue
            got = None
            for url in e["urls"]:
                try:
                    r = client.get(url)
                except httpx.HTTPError as err:
                    print(f"  {e['filename']}: error {err} <- {url}")
                    continue
                if r.status_code == 200 and r.content[:4] == b"%PDF":
                    dest.write_bytes(r.content)
                    got = url
                    break
                print(f"  {e['filename']}: {r.status_code} {r.headers.get('content-type', '')[:30]} <- {url}")
                time.sleep(0.5)
            print(("OK   " if got else "FAIL ") + e["filename"] + (f"  <- {got}" if got else ""))
            ok += bool(got)
    print(f"{ok}/{len(entries)} downloaded")


if __name__ == "__main__":
    main()
