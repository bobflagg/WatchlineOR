#!/usr/bin/env python3
"""Export the latest annotation per (pair, annotator) as annotations.jsonl (to stdout).

Hand this back to the producing project, which rejoins it with the private blinding key to score.
Usage:  python scripts/export_annotations.py > annotations.jsonl
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from watchline_or.review import store


def main() -> None:
    for row in store.latest():
        print(json.dumps(row))


if __name__ == "__main__":
    main()
