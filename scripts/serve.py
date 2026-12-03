#!/usr/bin/env python3
"""Start the review app:  uv run python scripts/serve.py   (or scripts/serve.sh [PAIR_ID] to open a pair)."""
import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("watchline_or.review.app:app", host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")))
