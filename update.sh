#!/bin/bash
# update.sh — Fetch latest ORCA data and log results.
# Called by launchd daily. Can also be run manually anytime.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$SCRIPT_DIR/data/update.log"

# Keep log to last 500 lines
if [ -f "$LOG_FILE" ] && [ "$(wc -l < "$LOG_FILE")" -gt 500 ]; then
    tail -400 "$LOG_FILE" > "$LOG_FILE.tmp" && mv "$LOG_FILE.tmp" "$LOG_FILE"
fi

echo "========================================" >> "$LOG_FILE"
echo "Update started: $(date)" >> "$LOG_FILE"

python "$SCRIPT_DIR/fetch_orca.py" >> "$LOG_FILE" 2>&1
STATUS=$?

if [ $STATUS -eq 0 ]; then
    echo "Update succeeded: $(date)" >> "$LOG_FILE"
else
    echo "Update FAILED (exit $STATUS): $(date)" >> "$LOG_FILE"
fi

echo "========================================" >> "$LOG_FILE"
exit $STATUS
