#!/usr/bin/env python3
"""Local Job Hunter deployment health check."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_healthcheck(root: Path = ROOT, web_url: str = "http://127.0.0.1:8765/api/status", check_web: bool = True) -> list[str]:
    errors: list[str] = []
    try:
        source = (root / "config.py").read_text(encoding="utf-8")
        compile(source, str(root / "config.py"), "exec")
    except (OSError, SyntaxError) as exc:
        errors.append(f"config.py: {exc}")
    app_home = (root / Path(os.getenv("JOBHUNTER_HOME", ".")).expanduser()).resolve()
    state_dir = (app_home / os.getenv("JOBHUNTER_STATE_DIR", ".")).resolve()
    for directory in dict.fromkeys((app_home, state_dir, app_home / "data", app_home / "rapports", app_home / "packs")):
        try:
            directory.mkdir(parents=True, exist_ok=True)
            if not os.access(directory, os.W_OK):
                errors.append(f"Répertoire non inscriptible: {directory}")
        except OSError as exc:
            errors.append(f"Répertoire inaccessible {directory}: {exc}")
    for filename, expected in (("seen_jobs.json", list), ("applications.json", dict), ("pending_notifications.json", list)):
        path = state_dir / filename
        if not path.exists() and filename == "applications.json":
            continue
        if not path.exists():
            continue
        try:
            if not isinstance(json.loads(path.read_text(encoding="utf-8")), expected):
                errors.append(f"{filename}: type JSON inattendu (attendu {expected.__name__})")
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{filename}: JSON invalide ({exc})")
    if check_web:
        try:
            with urllib.request.urlopen(web_url, timeout=3) as response:
                if response.status != 200:
                    errors.append(f"Serveur web: HTTP {response.status}")
                else:
                    data = json.loads(response.read().decode("utf-8"))
                    if not isinstance(data, dict):
                        errors.append("Serveur web: réponse /api/status invalide")
        except Exception as exc:
            errors.append(f"Serveur web indisponible ({web_url}): {type(exc).__name__}: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Vérifie la configuration et le service local Job Hunter")
    parser.add_argument("--url", default="http://127.0.0.1:8765/api/status")
    parser.add_argument("--skip-web", action="store_true", help="ignore l'état HTTP du tableau de bord")
    args = parser.parse_args()
    errors = run_healthcheck(web_url=args.url, check_web=not args.skip_web)
    if errors:
        for error in errors:
            print(f"ERREUR: {error}", file=sys.stderr)
        return 1
    print("OK: configuration, permissions, fichiers d’état et interface vérifiés.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
