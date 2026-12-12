#!/usr/bin/env bash
# Warm wait for a Muse Hub external agent: keep polling for follow-up work
# for up to WAIT_SECS (default 180) after finishing a batch, so a new task
# does not pay a cold start. Prints NEW_MESSAGES + one JSON line, or
# IDLE_TIMEOUT when the window expires.
set -uo pipefail

BASE_URL="${MUSE_BASE_URL:-http://127.0.0.1:8910}"
TOKEN="${MUSE_AGENT_TOKEN:?MUSE_AGENT_TOKEN is required}"
STATE_DIR="${MUSE_HUB_STATE_DIR:-$HOME/hooks/state}"
DATA_DIR="${MUSE_HUB_DATA_DIR:-$HOME/muse-hub}"
WARM_MARKER="$STATE_DIR/muse-hub-warm"
TIMING_LOG="$DATA_DIR/timing.log"
WAIT_SECS="${1:-180}"
POLL_SECONDS="${MUSE_HUB_POLL_SECONDS:-4}"
mkdir -p "$STATE_DIR" "$DATA_DIR" "$(dirname "$TIMING_LOG")"
touch "$WARM_MARKER"

lock_file="$STATE_DIR/muse-hub-poll.lock"
exec 9>"$lock_file"

cleanup() {
  rm -f "$WARM_MARKER"
}
trap cleanup EXIT

end=$(( $(date +%s) + WAIT_SECS ))
while [ "$(date +%s)" -lt "$end" ]; do
  # Keep the marker fresh even when another poller holds the lock.
  touch "$WARM_MARKER"
  if ! flock -n 9; then
    sleep 1
    continue
  fi
  remaining=$(( end - $(date +%s) ))
  wait_seconds="$POLL_SECONDS"
  [ "$remaining" -lt "$wait_seconds" ] && wait_seconds="$remaining"
  [ "$wait_seconds" -lt 1 ] && wait_seconds=1
  payload_file="$DATA_DIR/warm-$(date +%s%N).json"
  http_code="$(curl --silent --show-error --max-time $((wait_seconds + 5)) \
    -o "$payload_file" -w '%{http_code}' \
    -H "Authorization: Bearer $TOKEN" \
    "$BASE_URL/api/agent-bridge/poll?timeout=$wait_seconds&limit=10" || echo 000)"
  if [ "$http_code" = "200" ] && python3 - "$payload_file" <<'PY'
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8")).get("data", {})
except Exception:
    sys.exit(1)
sys.exit(0 if (data.get("items") or data.get("interactions")) else 1)
PY
  then
    date +'%s.%N wake warm' >> "$TIMING_LOG" || true
    echo "NEW_MESSAGES"
    cat "$payload_file"
    rm -f "$payload_file"
    exit 0
  fi
  rm -f "$payload_file"
  flock -u 9
done
echo "IDLE_TIMEOUT"
