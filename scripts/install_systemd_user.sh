#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR" "$PROJECT_DIR/logs"
install -m 0644 "$PROJECT_DIR"/deploy/systemd-user/jobhunter-*.service "$UNIT_DIR/"
install -m 0644 "$PROJECT_DIR"/deploy/systemd-user/jobhunter-*.timer "$UNIT_DIR/"
systemctl --user daemon-reload
systemctl --user enable --now jobhunter-web.service jobhunter-scan.timer jobhunter-prospect-scan.timer jobhunter-prospect-digest.timer
systemctl --user list-timers jobhunter-scan.timer jobhunter-prospect-scan.timer jobhunter-prospect-digest.timer
