#!/usr/bin/env python3
"""Import a blinded review_queue.jsonl into the tool's data dir (validating the blinding contract).

Usage:  python scripts/import_queue.py path/to/review_queue.jsonl  (copies the queue into snapshot/; build the snapshot with build_snapshot.py)
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from watchline_or.config import REVIEW_QUEUE
from watchline_or.review.queue import load_queue


def main(src: str) -> None:
    pairs = load_queue(src)   # raises on any blinding violation
    dst = Path(REVIEW_QUEUE)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    print(f"imported {len(pairs):,} pairs -> {dst}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: import_queue.py <review_queue.jsonl>")
    main(sys.argv[1])
