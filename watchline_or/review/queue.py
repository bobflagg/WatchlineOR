"""Load the blinded review queue (review_queue.jsonl). Blinded by construction — see the schema."""
from __future__ import annotations

import json

from watchline_or.config import REVIEW_QUEUE

# Fields that must NEVER appear in the queue (blinding). Presence is a contract violation.
_FORBIDDEN = {"stratum", "signal", "watchline", "wow", "decision", "label", "anchor"}


def load_queue(path: str | None = None) -> list[dict]:
    pairs: list[dict] = []
    with open(path or REVIEW_QUEUE) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            pair = json.loads(line)
            leaked = _FORBIDDEN & set(pair)
            if leaked:
                raise ValueError(f"blinding violation in queue: pair {pair.get('pair_id')} leaks {leaked}")
            pairs.append(pair)
    return pairs


def pair_by_id(pairs: list[dict], pair_id: str) -> dict | None:
    return next((p for p in pairs if p["pair_id"] == pair_id), None)
