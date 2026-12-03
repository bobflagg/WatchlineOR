#!/usr/bin/env bash
# Start the Watchline OR server; optionally open one pair's review page in the browser.
#
#   scripts/serve.sh              # serve at http://127.0.0.1:8000/
#   scripts/serve.sh P0012        # serve and open the P0012 review page
#   ANNOTATOR=demo PORT=8000 scripts/serve.sh P0012
#
set -euo pipefail
cd "$(dirname "$0")/.."

HOST=${HOST:-127.0.0.1}
PORT=${PORT:-8000}
ANNOTATOR=${ANNOTATOR:-demo}
BASE="http://$HOST:$PORT"
PAIR=${1:-}

if [ -n "$PAIR" ]; then
  URL="$BASE/pair/$PAIR?annotator=$ANNOTATOR"
  echo "Will open $URL once the server is ready…"
  (
    for _ in $(seq 1 60); do
      if curl -sf -o /dev/null "$BASE/"; then
        if command -v open >/dev/null 2>&1; then open "$URL"; else echo "Open: $URL"; fi
        break
      fi
      sleep 0.5
    done
  ) &
fi

echo "Serving Watchline OR at $BASE/  (Ctrl-C to stop)"
exec uv run python scripts/serve.py
