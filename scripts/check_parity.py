#!/usr/bin/env python3
"""Maintainer check: the snapshot-backed dossier must equal the Postgres-backed one (original tool).

Run from the ORIGINAL owner-review project (it supplies psycopg and the Postgres records layer):
  cd ../owner-review && uv run python ../WatchlineOR/scripts/check_parity.py [PAIR_ID ...]
With no pair ids, every pair in the snapshot's queue is checked. Exit code 1 on any difference.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

NEW = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(NEW), str(Path.cwd())]          # new package + the original owner_review (cwd)

from owner_review.records import dossier as old_d, db as old_db   # noqa: E402
from watchline_or.records import dossier as new_d, db as new_db   # noqa: E402
from watchline_or.review.queue import load_queue                    # noqa: E402


def norm(x):
    """JSON-roundtrip (dates/Decimals -> str) and treat ''/None alike; list order preserved."""
    return json.loads(json.dumps(x, default=str, sort_keys=True))


def diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            yield from diff(a.get(k), b.get(k), f"{path}.{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            yield from diff(x, y, f"{path}[{i}]")
    elif a != b and not (a in (None, "") and b in (None, "")):
        yield f"{path}: {a!r} != {b!r}"


def main() -> None:
    wanted = set(sys.argv[1:])
    pairs = [p for p in load_queue() if not wanted or p["pair_id"] in wanted]
    pg, lite = old_db.connect(), new_db.connect()
    bad = 0
    for p in pairs:
        old = norm(old_d.pair_dossier(pg, p, with_dos=True))
        new = norm(new_d.pair_dossier(lite, p, with_dos=True))
        diffs = list(diff(old, new))
        if diffs:
            bad += 1
            print(f"{p['pair_id']}: {len(diffs)} differences")
            for d in diffs[:8]:
                print("   ", d)
    print(f"{len(pairs) - bad}/{len(pairs)} pairs identical")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
