"""Local, refreshable registry of public employer ATS boards.

The upstream directory is only an index of public board identifiers. Each
board is queried through its vendor's public jobs endpoint by collectors.py.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any

import requests

import config

LOG = logging.getLogger(__name__)
CATALOG_PATH = config.BASE_DIR / "data" / "ats_catalog.json"
CATALOG_URL = os.getenv(
    "ATS_CATALOG_URL",
    "https://raw.githubusercontent.com/veresk06/open-ats-feed/main/actor/data/companies.json",
)
LUXEMBOURG_EMPLOYERS = {
    "intech", "sword group", "sii luxembourg", "sopra steria", "capgemini",
    "ctg", "alten", "akkodis", "randstad luxembourg", "adecco luxembourg",
    "hays luxembourg", "michael page", "robert half", "huxley", "computer futures",
    "ey", "pwc", "deloitte", "kpmg", "arendt", "clearstream", "spuerkeess",
    "bcee", "bgl", "bnp paribas", "caceis", "atos", "atos it solutions",
    "amazon luxembourg", "ses", "rtl", "unilu", "university of luxembourg",
}
VENDOR_ALIASES = {
    "greenhouse": "greenhouse", "gh": "greenhouse", "lever": "lever",
    "ashby": "ashby", "breezy": "breezy", "breezyhr": "breezy",
    "recruitee": "recruitee", "teamtailor": "teamtailor",
}


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _row_to_board(row: dict[str, Any]) -> dict[str, str] | None:
    vendor = _text(row.get("ats_vendor") or row.get("platform") or row.get("vendor") or row.get("provider") or row.get("ats") or row.get("ats_type") or row.get("type") or row.get("kind")).casefold()
    kind = next((canonical for alias, canonical in VENDOR_ALIASES.items() if alias in vendor), None)
    company = _text(row.get("company_name") or row.get("display_name") or row.get("company") or row.get("name") or row.get("employer"))
    slug = _text(row.get("board_slug") or row.get("company_slug") or row.get("board_id") or row.get("slug") or row.get("token") or row.get("board") or row.get("ats_code") or row.get("company"))
    if not kind or not slug:
        return None
    # Some catalogs store a public board URL rather than the vendor token.
    slug = slug.rstrip("/").split("/")[-1]
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", slug):
        return None
    company = company or slug
    return {"name": f"{company} ({kind.title()})", "kind": kind, "company": slug,
            "company_name": company, "catalog": "Open ATS Feed"}


def _rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("companies", "boards", "data", "results", "items"):
            if isinstance(payload.get(key), list):
                return [row for row in payload[key] if isinstance(row, dict)]
        grouped: list[dict[str, Any]] = []
        for vendor, values in payload.items():
            if VENDOR_ALIASES.get(str(vendor).casefold()) and isinstance(values, list):
                grouped.extend({"ats_vendor": vendor, **row} for row in values if isinstance(row, dict))
        if grouped:
            return grouped
    raise ValueError("format de catalogue ATS non reconnu")


def parse_catalog(payload: Any) -> list[dict[str, str]]:
    """Normalize supported public directory shapes and remove duplicates."""
    unique: dict[tuple[str, str], dict[str, str]] = {}
    for row in _rows(payload):
        board = _row_to_board(row)
        if board:
            unique[(board["kind"], board["company"].casefold())] = board
    return list(unique.values())


def read_catalog(path: Path = CATALOG_PATH) -> list[dict[str, str]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return parse_catalog(payload)
    except FileNotFoundError:
        return []
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        LOG.warning("Catalogue ATS local illisible (%s)", type(exc).__name__)
        return []


def refresh_catalog(url: str = CATALOG_URL, path: Path = CATALOG_PATH) -> int:
    """Download the public board index and atomically cache a normalized copy."""
    response = requests.get(url, timeout=(8, 45), headers={
        "User-Agent": "JobHunter/3.0 (public job board index; contact: local user agent)",
        "Accept": "application/json,text/csv,*/*",
    })
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").casefold()
    if "csv" in content_type or url.casefold().endswith(".csv"):
        payload: Any = list(csv.DictReader(response.text.splitlines()))
    else:
        payload = response.json()
    boards = parse_catalog(payload)
    if not boards:
        raise ValueError("aucun board exploitable dans le catalogue reçu")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="ats-catalog-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"source": url, "boards": boards}, handle, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return len(boards)


def _is_luxembourg_priority(board: dict[str, str]) -> bool:
    name = re.sub(r"[^a-z0-9]+", " ", board.get("company_name", "").casefold()).strip()
    padded_name = f" {name} "
    if any(f" {re.sub(r'[^a-z0-9]+', ' ', employer).strip()} " in padded_name for employer in LUXEMBOURG_EMPLOYERS):
        return True
    return board.get("priority_zone", "").casefold() == "luxembourg"


def active_boards(limit: int | None = None, *, dry_run: bool = False) -> list[dict[str, str]]:
    """Return known Luxembourg employers first, then a stable rotating global batch."""
    seeded = [{**item,
               "priority_zone": "Luxembourg" if _is_luxembourg_priority(item) else "International",
               "priority": 0 if _is_luxembourg_priority(item) else 1} for item in config.ATS_BOARDS]
    catalog = read_catalog()
    known = {(b["kind"].casefold(), b["company"].casefold()) for b in seeded}
    rest = []
    for board in catalog:
        key = (board["kind"].casefold(), board["company"].casefold())
        if key in known:
            continue
        known.add(key)
        board["priority_zone"] = "Luxembourg" if _is_luxembourg_priority(board) else "International"
        board["priority"] = 0 if board["priority_zone"] == "Luxembourg" else 1
        rest.append(board)
    lux = [board for board in rest if board["priority"] == 0]
    global_boards = [board for board in rest if board["priority"] != 0]
    seeded_lux = [board for board in seeded if board["priority"] == 0]
    seeded_global = [board for board in seeded if board["priority"] != 0]
    ordered = seeded_lux + lux + seeded_global + global_boards
    cap = limit if limit is not None else config.ATS_SCAN_LIMIT
    cap = max(len(seeded), cap) if catalog else len(seeded)
    if len(ordered) <= cap:
        return ordered
    # Rotate the global tail between runs; always include Luxembourg-priority boards first.
    front = seeded_lux + lux + seeded_global
    tail = global_boards
    remaining = max(0, cap - len(front))
    if not tail or not remaining:
        return front[:cap]
    state_path = config.BASE_DIR / "data" / "ats_catalog_cursor.json"
    try:
        cursor = int(json.loads(state_path.read_text(encoding="utf-8")).get("cursor", 0)) % len(tail)
    except (OSError, ValueError, TypeError, AttributeError):
        cursor = 0
    selected = [tail[(cursor + i) % len(tail)] for i in range(min(remaining, len(tail)))]
    # Cursor mutation is only done by normal scan flow; dry-run remains read-only.
    if not dry_run:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"cursor": (cursor + len(selected)) % len(tail)}), encoding="utf-8")
    return (front + selected)[:cap]
