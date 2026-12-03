"""Configuration — environment variables only (no secrets, no database credentials needed to review)."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:   # optional: a local .env (TRAINING_URL, paths) — python-dotenv ships with the `build` extra
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

# Self-contained, read-only snapshot of the public records for the pairs in the queue
# (built once by scripts/build_snapshot.py; shipped with the repo).
SNAPSHOT_PATH = os.environ.get("WATCHLINE_SNAPSHOT", str(ROOT / "snapshot" / "records.sqlite"))

# The blinded pair list to review, and the local (per-annotator, never committed) annotation store.
REVIEW_QUEUE = os.environ.get("REVIEW_QUEUE", str(ROOT / "snapshot" / "review_queue.jsonl"))
STORE_PATH = os.environ.get("OWNER_REVIEW_STORE", str(ROOT / "data" / "annotations.sqlite"))

# ACRIS public document viewer — deep link so annotators verify assembled deeds against source.
ACRIS_DOC_URL = "https://a836-acris.nyc.gov/DS/DocumentSearch/DocumentDetail?doc_id={documentid}"

# Reviewer guide linked from the tool header (set TRAINING_URL="" to hide it).
TRAINING_URL = os.environ.get("TRAINING_URL", "https://claude.ai/artifact/WD6E4wrJFTEqeqotTxr5cn")
