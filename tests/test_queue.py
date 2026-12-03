"""The queue loader enforces the blinding contract — a leaked field must raise, not slip through."""
import json

import pytest

from watchline_or.review.queue import load_queue, pair_by_id

_CLEAN = {"pair_id": "P1", "a": {"ref": "A", "name": "X", "bbls": ["1"]},
          "b": {"ref": "B", "name": "Y", "bbls": ["2"]}}


def _write(tmp_path, *objs):
    p = tmp_path / "q.jsonl"
    p.write_text("\n".join(json.dumps(o) for o in objs) + "\n")
    return str(p)


def test_loads_clean_queue(tmp_path):
    pairs = load_queue(_write(tmp_path, _CLEAN))
    assert len(pairs) == 1
    assert pair_by_id(pairs, "P1")["a"]["name"] == "X"


def test_rejects_blinding_leak(tmp_path):
    leaked = {**_CLEAN, "pair_id": "P2", "signal": "acris-deed"}  # signal must never be in the queue
    with pytest.raises(ValueError):
        load_queue(_write(tmp_path, leaked))
