"""Read-only connection to the records snapshot (SQLite). Rows come back as dicts."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from watchline_or.config import SNAPSHOT_PATH


def _dict_row(cur, row):
    return {d[0]: v for d, v in zip(cur.description, row)}


def connect(path: str | None = None):
    """A read-only connection (dict rows). The tool never writes to the records snapshot."""
    p = Path(path or SNAPSHOT_PATH)
    if not p.exists():
        raise FileNotFoundError(f"records snapshot not found: {p} (see README: build or fetch the snapshot)")
    conn = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = _dict_row
    return conn


def norm_name(name: str) -> str:
    """Fold an entity name for matching: uppercase, strip non-alphanumerics."""
    return re.sub(r"[^A-Z0-9]", "", (name or "").upper())


def marks(n: int) -> str:
    """'?,?,?' placeholders for an IN (...) list."""
    return ",".join("?" * n)
