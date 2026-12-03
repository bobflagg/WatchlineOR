"""Append-only SQLite annotation store. Every submission is a new row (immutable log); the latest
row per (pair, annotator) wins at export. No answer key is ever stored here."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from watchline_or.config import STORE_PATH

_DDL = """
CREATE TABLE IF NOT EXISTS annotations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    pair_id        TEXT NOT NULL,
    annotator_id   TEXT NOT NULL,
    label          TEXT NOT NULL,
    evidence_tiers TEXT NOT NULL,   -- json array
    c2_checks      TEXT,            -- json object or null
    severe         INTEGER,         -- 1/0/null: DIFFERENT call flagged consequential-if-conflated
    rationale      TEXT,
    duration_ms    INTEGER,
    ts             TEXT NOT NULL
)
"""


def _conn() -> sqlite3.Connection:
    Path(STORE_PATH).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(STORE_PATH)
    c.row_factory = sqlite3.Row
    c.execute(_DDL)
    # Migrate a pre-`severe` table in place (additive, nullable — old rows read back as null).
    if "severe" not in {r["name"] for r in c.execute("PRAGMA table_info(annotations)")}:
        c.execute("ALTER TABLE annotations ADD COLUMN severe INTEGER")
    return c


def record(pair_id, annotator_id, label, evidence_tiers, c2_checks, rationale, duration_ms,
           severe=None) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO annotations(pair_id,annotator_id,label,evidence_tiers,c2_checks,"
            "severe,rationale,duration_ms,ts) VALUES(?,?,?,?,?,?,?,?,?)",
            (pair_id, annotator_id, label, json.dumps(evidence_tiers),
             json.dumps(c2_checks) if c2_checks is not None else None,
             None if severe is None else int(bool(severe)),
             rationale, duration_ms, datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")))


def done_pairs(annotator_id: str) -> set[str]:
    with _conn() as c:
        return {r["pair_id"] for r in c.execute(
            "SELECT DISTINCT pair_id FROM annotations WHERE annotator_id=?", (annotator_id,))}


def latest() -> list[dict]:
    """Latest annotation per (pair_id, annotator_id) — the export view for scoring."""
    with _conn() as c:
        rows = c.execute(
            "SELECT pair_id,annotator_id,label,evidence_tiers,c2_checks,severe,rationale,duration_ms,ts "
            "FROM annotations a WHERE id = (SELECT max(id) FROM annotations b "
            "WHERE b.pair_id=a.pair_id AND b.annotator_id=a.annotator_id) "
            "ORDER BY pair_id, annotator_id").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["evidence_tiers"] = json.loads(d["evidence_tiers"])
        d["c2_checks"] = json.loads(d["c2_checks"]) if d["c2_checks"] else None
        d["severe"] = None if d["severe"] is None else bool(d["severe"])
        out.append(d)
    return out
