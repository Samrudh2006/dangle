"""Build the measurement corpus from the Tranco list.

The corpus is a deterministic slice of the public Tranco ranking, not a list
picked to make the tool look good. The rule is written here, the list id and the
date are saved with it, and anyone can rebuild the same 200 domains from the
same Tranco release.

    python3 bench/corpus.py --start 5000 --end 200000 --step 975

Tranco: https://tranco-list.eu/ (free, no key).
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
import zipfile
import io
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import atomic_io  # noqa: E402

UA = "dangle-corpus/1.0 (+https://github.com/Samrudh2006/dangle)"


def latest_list() -> dict:
    req = urllib.request.Request("https://tranco-list.eu/api/lists/date/latest", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def download(list_id: str) -> list:
    url = "https://tranco-list.eu/download/%s/1000000" % list_id
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = resp.read()
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            name = zf.namelist()[0]
            text = zf.read(name).decode("utf-8", "replace")
    else:
        text = raw.decode("utf-8", "replace")
    rows = []
    for line in text.splitlines():
        parts = line.strip().split(",")
        if len(parts) == 2 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1].strip().lower()))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=5000)
    ap.add_argument("--end", type=int, default=200000)
    ap.add_argument("--step", type=int, default=975)
    ap.add_argument("--out", default="bench/data/corpus.json")
    args = ap.parse_args()
    meta = latest_list()
    rows = download(meta["list_id"])
    picked = [(rank, domain) for rank, domain in rows if args.start <= rank <= args.end and rank % args.step == 0]
    doc = {
        "source": "Tranco",
        "list_id": meta["list_id"],
        "list_created_on": meta.get("created_on"),
        "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": "Tranco rank between %d and %d inclusive, rank %% %d == 0" % (args.start, args.end, args.step),
        "domains": [d for _, d in picked],
        "ranks": [r for r, _ in picked],
    }
    atomic_io.write_json(args.out, doc, indent=1)
    print("corpus: %d domains from Tranco %s (%s)" % (len(doc["domains"]), meta["list_id"], doc["list_created_on"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
