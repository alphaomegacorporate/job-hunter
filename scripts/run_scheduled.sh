#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT/logs"
LOG_FILE="$LOG_DIR/job_hunter.log"
LOCK_FILE="$ROOT/.job_hunter.lock"
PYTHON="$ROOT/venv/bin/python"

mkdir -p "$LOG_DIR"
if [[ ! -x "$PYTHON" ]]; then
  printf 'Job Hunter: environnement Python absent (%s)\n' "$PYTHON" >&2
  exit 1
fi

# Keep morning/evening runs from overlapping and rotate the log above 2 MiB.
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  printf '%s Une collecte est déjà en cours; exécution ignorée.\n' "$(date --iso-8601=seconds)" >> "$LOG_FILE"
  exit 0
fi
if [[ -f "$LOG_FILE" && $(stat -c '%s' "$LOG_FILE") -ge 2097152 ]]; then
  mv -f "$LOG_FILE" "$LOG_FILE.1"
fi

cd "$ROOT"
printf '\n%s Démarrage planifié.\n' "$(date --iso-8601=seconds)" >> "$LOG_FILE"
PYTHONUNBUFFERED=1 "$PYTHON" "$ROOT/job_hunter.py" >> "$LOG_FILE" 2>&1
