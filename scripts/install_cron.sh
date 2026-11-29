#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNNER="$ROOT/scripts/run_scheduled.sh"
PROSPECT_RUNNER="$ROOT/scripts/run_prospect.sh"
BEGIN="# BEGIN JOB_HUNTER_AUTOMATION"
END="# END JOB_HUNTER_AUTOMATION"
CURRENT="$(mktemp)"
UPDATED="$(mktemp)"
ERRORS="$(mktemp)"
trap 'rm -f "$CURRENT" "$UPDATED" "$ERRORS"' EXIT

if crontab -l >"$CURRENT" 2>"$ERRORS"; then
  :
elif grep -qi 'no crontab for' "$ERRORS"; then
  : >"$CURRENT"
else
  cat "$ERRORS" >&2
  printf 'Impossible de lire votre crontab; aucune modification effectuée.\n' >&2
  exit 1
fi

# Replace only this tool's marked block; preserve every other cron entry.
awk -v begin="$BEGIN" -v end="$END" '
  $0 == begin { skip = 1; next }
  $0 == end { skip = 0; next }
  !skip { print }
' "$CURRENT" >"$UPDATED"

if [[ "${1:-}" == "--remove" ]]; then
  crontab "$UPDATED"
  printf 'Planification Job Hunter supprimée.\n'
  exit 0
elif [[ $# -gt 0 ]]; then
  printf 'Usage: %s [--remove]\n' "$0" >&2
  exit 2
fi

cat >>"$UPDATED" <<CRON
$BEGIN
# Horaire local de la machine; cron lance ces tâches lorsque le PC est allumé.
0 8 * * * "$RUNNER"
40 13 * * * "$RUNNER"
30 19 * * * "$RUNNER"
# Collect local business leads after the morning job scan; send one top-five digest after the last daily scan.
30 8 * * * "$PROSPECT_RUNNER" scan
40 19 * * * "$PROSPECT_RUNNER" digest
$END
CRON

crontab "$UPDATED"
printf 'Veille emplois installée à 08:00, 13:40 et 19:30; prospection à 08:30 et digest Telegram à 19:40 (heure locale).\n'
printf 'Le digest contient au maximum cinq prospects uniques par jour.\n'
printf 'Pour retirer ces deux tâches: %s --remove\n' "$0"
