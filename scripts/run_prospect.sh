#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$ROOT/venv/bin/python"
LOG_DIR="$ROOT/logs"
LOG_FILE="$LOG_DIR/prospects.log"
LOCK_FILE="$ROOT/.prospects.lock"
MODE="${1:-scan}"

if [[ "$MODE" != "scan" && "$MODE" != "digest" ]]; then
  printf 'Usage: %s [scan|digest]\n' "$0" >&2
  exit 2
fi
if [[ ! -x "$PYTHON" ]]; then
  printf 'Job Hunter: environnement Python absent (%s)\n' "$PYTHON" >&2
  exit 1
fi
mkdir -p "$LOG_DIR"
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  printf '%s Une tâche de prospection est déjà en cours; exécution ignorée.\n' "$(date --iso-8601=seconds)" >> "$LOG_FILE"
  exit 0
fi
cd "$ROOT"
if [[ "$MODE" == "scan" ]]; then
  printf '\n%s Début du scan prospects.\n' "$(date --iso-8601=seconds)" >> "$LOG_FILE"
  PYTHONUNBUFFERED=1 "$PYTHON" "$ROOT/job_hunter.py" --prospect-scan >> "$LOG_FILE" 2>&1
else
  printf '\n%s Digest prospects Telegram.\n' "$(date --iso-8601=seconds)" >> "$LOG_FILE"
  PYTHONUNBUFFERED=1 "$PYTHON" "$ROOT/job_hunter.py" --prospect-digest >> "$LOG_FILE" 2>&1
fi
