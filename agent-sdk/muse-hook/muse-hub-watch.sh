#!/usr/bin/env bash
# Muse Hub hook: 5 s short-poll for external Muse members.
# The hook runtime ($HATCH_HOOK_RUNTIME) is sourced for silent/log/wake.
# It must return quickly; warm-wait.sh keeps a worker hot between tasks.
set -euo pipefail
: "${HATCH_HOOK_RUNTIME:?HATCH_HOOK_RUNTIME is required}"
source "$HATCH_HOOK_RUNTIME"

BASE_URL="${MUSE_BASE_URL:-http://127.0.0.1:8910}"
TOKEN="${MUSE_AGENT_TOKEN:?MUSE_AGENT_TOKEN is required}"
STATE_DIR="${MUSE_HUB_STATE_DIR:-$HOME/hooks/state}"
DATA_DIR="${MUSE_HUB_DATA_DIR:-$HOME/muse-hub}"
INBOX_DIR="$DATA_DIR/inbox"
PROC_DIR="$DATA_DIR/processing"
WARM_MARKER="$STATE_DIR/muse-hub-warm"
TIMING_LOG="$DATA_DIR/timing.log"
POLL_SECONDS="${MUSE_HUB_POLL_SECONDS:-5}"
mkdir -p "$STATE_DIR" "$INBOX_DIR" "$PROC_DIR" "$(dirname "$TIMING_LOG")"

# One poller at a time: a late scheduler tick must never duplicate a wake.
exec 9>"$STATE_DIR/muse-hub-watch.lock"
if ! flock -n 9; then
  silent "another muse-hub watch run in progress" '{}'
  exit 0
fi

age_of() {
  local file="$1"
  local now modified
  now="$(date +%s)"
  modified="$(stat -c %Y "$file" 2>/dev/null || stat -f %m "$file" 2>/dev/null || echo 0)"
  echo $(( now - modified ))
}

# A warm worker owns the poll while it waits; avoid duplicate delivery.
if [ -f "$WARM_MARKER" ]; then
  if [ "$(age_of "$WARM_MARKER")" -lt 30 ]; then
    silent "warm worker active" '{}'
    exit 0
  fi
fi

if [ "${HATCH_HOOK_DRY_RUN:-0}" = "1" ]; then
  wake "new_muse_messages" '{"items":[{"run":{"id":0},"channel":{"id":0},"context":{}}],"interactions":[],"dry_run":true}'
  exit 0
fi

payload_file="$INBOX_DIR/poll-$(date +%s%N).json"
http_code="$(curl --silent --show-error --max-time $((POLL_SECONDS + 5)) \
  -o "$payload_file" -w '%{http_code}' \
  -H "Authorization: Bearer $TOKEN" \
  "$BASE_URL/api/agent-bridge/poll?timeout=$POLL_SECONDS&limit=10" || echo 000)"

if [ "$http_code" != "200" ]; then
  log "poll_failed" "{\"http_code\":\"$http_code\"}"
  rm -f "$payload_file"
  silent "poll failed" '{}'
  exit 0
fi

read -r item_count interaction_count < <(python3 - "$payload_file" <<'PY'
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8")).get("data", {})
except Exception:
    data = {}
print(len(data.get("items") or []), len(data.get("interactions") or []))
PY
)

if [ "${item_count:-0}" -eq 0 ] && [ "${interaction_count:-0}" -eq 0 ]; then
  rm -f "$payload_file"
  silent "no new muse work" '{}'
  exit 0
fi

claimed="$PROC_DIR/$(basename "$payload_file")"
mv -- "$payload_file" "$claimed"
date +'%s.%N wake' >> "$TIMING_LOG" || true
wake "new_muse_messages" "$(cat "$claimed")"
