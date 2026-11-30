"""Store recent connector outcomes without URLs, account data or error logs."""
from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import config

PATH = config.DATA_DIR / "source-history.sqlite3"
LOG = logging.getLogger(__name__)


class SourceResults(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.results: dict[str, tuple] = {}

    def emit(self, record: logging.LogRecord) -> None:
        result = getattr(record, "source_result", None)
        if result:
            name, status, count, reason = result
            stamp = datetime.now(timezone.utc).isoformat()
            self.results[name] = (name, status, count, stamp, reason)


def save(results: dict, path: Path = PATH) -> None:
    if not results:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as database, database:
        database.execute("""CREATE TABLE IF NOT EXISTS sources (
            name TEXT PRIMARY KEY, status TEXT NOT NULL, count INTEGER NOT NULL, attempted_at TEXT NOT NULL,
            success_at TEXT, failure_at TEXT, failure_reason TEXT)""")
        database.executemany("""INSERT INTO sources VALUES (
            :name, :status, :count, :stamp,
                CASE WHEN :status = 'OK' THEN :stamp END,
                CASE WHEN :status = 'ERROR' THEN :stamp END, :reason)
            ON CONFLICT(name) DO UPDATE SET
                status = CASE WHEN excluded.attempted_at >= attempted_at THEN excluded.status ELSE status END,
                count = CASE WHEN excluded.attempted_at >= attempted_at THEN excluded.count ELSE count END,
                attempted_at = max(attempted_at, excluded.attempted_at),
                success_at = CASE WHEN excluded.success_at > coalesce(success_at, '') THEN excluded.success_at ELSE success_at END,
                failure_at = CASE WHEN excluded.failure_at > coalesce(failure_at, '') THEN excluded.failure_at ELSE failure_at END,
                failure_reason = CASE WHEN excluded.failure_at > coalesce(failure_at, '') THEN excluded.failure_reason ELSE failure_reason END""",
            (dict(zip(("name", "status", "count", "stamp", "reason"), result)) for result in results.values()),
        )


def read(path: Path = PATH) -> dict[str, dict]:
    if not path.is_file():
        return {}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as database:
            database.row_factory = sqlite3.Row
            return {row["name"]: dict(row) for row in database.execute("SELECT * FROM sources")}
    except (OSError, sqlite3.Error) as exc:
        LOG.warning("Historique des sources indisponible (%s).", type(exc).__name__)
        return {}
