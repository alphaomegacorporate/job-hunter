"""Shared application persistence for the dashboard and collection processes."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from filelock import FileLock


def lock(path: Path) -> FileLock:
    path.parent.mkdir(parents=True, exist_ok=True)
    return FileLock(str(path.with_suffix(".lock")), timeout=5, mode=0o600)


def read(path: Path, *, strict: bool = False) -> dict:
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, dict) or any(not isinstance(record, dict) for record in records.values()):
            raise ValueError("Le fichier de candidatures contient des enregistrements invalides.")
        return records
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        if strict:
            raise
        return {}


def write(path: Path, records: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".applications-", suffix=".tmp",
                                     encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(records, stream, ensure_ascii=False, indent=2)
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)
