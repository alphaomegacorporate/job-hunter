"""Collect speaker calls and pitch leads into the local conference tracker."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
from filelock import FileLock, Timeout
import requests

import config

CATALOG = "https://github.com/tech-conferences/conference-data"
CATALOG_RAW = "https://raw.githubusercontent.com/tech-conferences/conference-data/main/conferences"
TOPICS = ("android", "general", "ios", "javascript", "leadership", "php", "product", "python", "security", "typescript")
STATUSES = ("new", "saved", "submitted", "dismissed")
MAX_DOWNLOAD = 2 * 1024 * 1024
NAIROBI_SPEAKER = "https://www.africatechsummit.com/nairobi/call-for-speakers/"
NAIROBI_PITCH = "https://www.africatechsummit.com/investment-showcase/"


@dataclass(frozen=True)
class Call:
    url: str
    title: str
    kind: str
    source: str
    deadline: str = ""
    event_date: str = ""
    location: str = ""
    topic: str = ""


def target_year() -> int:
    value = os.environ.get("JOBHUNTER_CONFERENCE_YEAR", "")
    if value:
        if not re.fullmatch(r"\d{4}", value) or not 2027 <= int(value) <= 9999:
            raise ValueError("L’année de veille doit être comprise entre 2027 et 9999.")
        return int(value)
    return max(2027, date.today().year)


def _url(value: str) -> str:
    try:
        url = urlsplit(value)
        host = url.hostname
        if url.scheme not in {"https", "http"} or not host or url.username is not None:
            return ""
        if host == "www.google.com" and url.path == "/url":
            value = dict(parse_qsl(url.query)).get("url") or dict(parse_qsl(url.query)).get("q", "")
            url = urlsplit(value)
            if url.scheme not in {"https", "http"} or not url.hostname or url.username is not None:
                return ""
        if len(value) > 2000 or re.search(r"[\s\\\x00-\x1f]", value):
            return ""
        _ = url.port
        query = urlencode([(key, val) for key, val in parse_qsl(url.query, keep_blank_values=True)
                           if not key.casefold().startswith("utm_") and key not in {"gclid", "fbclid"}])
        return urlunsplit((url.scheme, url.netloc.lower(), url.path or "/", query, ""))
    except (TypeError, ValueError):
        return ""


def _iso(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return ""


def catalog_calls(rows: list, topic: str, year: int) -> list[Call]:
    calls = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("name") or "").strip()
        url = _url(str(row.get("cfpUrl") or ""))
        event_date = _iso(row.get("startDate"))
        if title and url and event_date.startswith(f"{year}-"):
            location = ", ".join(str(row[key]) for key in ("city", "country") if row.get(key))
            calls.append(Call(url, title[:250], "speaker", "Confs.tech", _iso(row.get("cfpEndDate")),
                              event_date, location[:150], topic))
    return calls


def feed_calls(content: bytes, kind: str) -> list[Call]:
    feed = feedparser.parse(content)
    if not feed.version or feed.bozo:
        raise ValueError("Flux RSS ou Atom invalide.")
    calls = []
    for entry in feed.entries[:100]:
        url = _url(entry.get("link", ""))
        title = re.sub(r"<[^>]*>", "", entry.get("title", "")).strip()
        if url and title:
            calls.append(Call(url, title[:250], kind, "RSS / Atom"))
    return calls


def _download(url: str) -> bytes:
    with requests.get(url, stream=True, timeout=(5, 10), headers={"User-Agent": "Job-Hunter/1 conference-watch"}) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            data.extend(chunk)
            if len(data) > MAX_DOWNLOAD:
                raise ValueError("Source trop volumineuse.")
        return bytes(data)


def sources(year: int) -> list[tuple[str, str, str]]:
    result = [(f"Confs.tech / {topic}", f"{CATALOG_RAW}/{year}/{topic}.json", topic) for topic in TOPICS]
    for kind, variable in (("speaker", "JOBHUNTER_SPEAKER_FEEDS"), ("pitch", "JOBHUNTER_PITCH_FEEDS")):
        urls = [part.strip() for part in os.environ.get(variable, "").split(",") if part.strip()]
        for index, url in enumerate(urls[:10], 1):
            result.append((f"Flux {kind} n°{index}", url, kind))
    return result


def collect(year: int) -> tuple[list[Call], list[str]]:
    def fetch(source: tuple[str, str, str]) -> tuple[list[Call], str]:
        label, url, topic = source
        try:
            if urlsplit(url).scheme != "https" or not _url(url):
                raise ValueError("URL HTTPS attendue.")
            content = _download(url)
            if topic in {"speaker", "pitch"}:
                return feed_calls(content, topic), ""
            rows = json.loads(content)
            if not isinstance(rows, list):
                raise ValueError("Catalogue invalide.")
            return catalog_calls(rows, topic, year), ""
        except requests.HTTPError as exc:
            if topic in TOPICS and exc.response is not None and exc.response.status_code == 404:
                return [], ""
            return [], f"{label} (HTTP {exc.response.status_code if exc.response is not None else 'inconnu'})"
        except (requests.RequestException, ValueError):
            return [], label

    calls, errors = {}, []
    if year == 2027:
        for kind, url, title in (
            ("speaker", NAIROBI_SPEAKER, "Africa Tech Summit Nairobi · Appel à speakers"),
            ("pitch", NAIROBI_PITCH, "Africa Tech Summit Nairobi · Investment Showcase"),
        ):
            calls[(kind, url)] = Call(url, title, kind, "Africa Tech Summit", event_date="2027-02-10",
                                      location="Nairobi, Kenya", topic="fintech, startup, investissement")
    with ThreadPoolExecutor(max_workers=6) as pool:
        for rows, error in pool.map(fetch, sources(year)):
            if error:
                errors.append(error)
            for row in rows:
                key = (row.kind, row.url)
                if key not in calls or row.deadline and not calls[key].deadline:
                    calls[key] = row
    return list(calls.values()), errors


def _db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS conference_calls (
                url TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, source TEXT NOT NULL,
                deadline TEXT NOT NULL, event_date TEXT NOT NULL, location TEXT NOT NULL,
                topic TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new',
                notified_deadline TEXT NOT NULL DEFAULT '', PRIMARY KEY (kind, url)
            );
        """)
    except sqlite3.Error:
        db.close()
        raise
    return db


def database() -> Path:
    return config.DATA_DIR / "conferences.sqlite3"


def save(calls: list[Call], path: Path) -> None:
    with closing(_db(path)) as db, db:
        db.executemany("""
            INSERT INTO conference_calls (url, kind, title, source, deadline, event_date, location, topic)
            VALUES (:url, :kind, :title, :source, :deadline, :event_date, :location, :topic)
            ON CONFLICT(kind, url) DO UPDATE SET title=excluded.title, source=excluded.source,
                deadline=excluded.deadline, event_date=excluded.event_date,
                location=excluded.location, topic=COALESCE(NULLIF(excluded.topic, ''), conference_calls.topic)
            WHERE excluded.source = 'Ajout manuel' OR
                  (conference_calls.source != 'Ajout manuel' AND
                   (excluded.source != 'RSS / Atom' OR conference_calls.source = 'RSS / Atom'))
        """, (asdict(call) for call in calls))


def add_manual(path: Path, payload: dict) -> None:
    kind = str(payload.get("kind", ""))
    title = str(payload.get("title", "")).strip()
    url = _url(str(payload.get("url", "")).strip())
    deadline = _iso(payload.get("deadline"))
    if kind not in {"speaker", "pitch"} or not title or not url or not deadline:
        raise ValueError("Indique un type, un titre, un lien HTTP(S) et la date limite officielle.")
    event_date = _iso(payload.get("event_date"))
    if payload.get("event_date") and not event_date:
        raise ValueError("Date de l’événement invalide.")
    save([Call(url, title[:250], kind, "Ajout manuel", deadline, event_date,
               str(payload.get("location", "")).strip()[:150])], path)


def list_calls(path: Path, year: int) -> list[dict]:
    if not path.exists():
        return []
    with closing(_db(path)) as db:
        rows = db.execute("""
            SELECT url, kind, title, source, deadline, event_date, location, topic, status
            FROM conference_calls
            WHERE event_date = '' OR substr(event_date, 1, 4) = ?
            ORDER BY CASE WHEN deadline = '' THEN 1 ELSE 0 END, deadline, title
        """, (str(year),)).fetchall()
    return [dict(row) for row in rows]


def set_status(path: Path, kind: str, url: str, status: str) -> bool:
    if kind not in {"speaker", "pitch"} or status not in STATUSES:
        raise ValueError("Statut de conférence invalide.")
    with closing(_db(path)) as db, db:
        return db.execute("UPDATE conference_calls SET status=? WHERE kind=? AND url=?",
                          (status, kind, url)).rowcount == 1


def notify_due(path: Path, year: int, today: date) -> int:
    from . import telegram

    with FileLock(str(path) + ".notify.lock", timeout=1), closing(_db(path)) as db:
        rows = db.execute("""
            SELECT kind, url, title, deadline FROM conference_calls
            WHERE status='saved' AND deadline BETWEEN ? AND ? AND notified_deadline != deadline
                  AND (event_date='' OR substr(event_date, 1, 4)=?)
            ORDER BY deadline, title LIMIT 5
        """, (today.isoformat(), (today + timedelta(days=14)).isoformat(), str(year))).fetchall()
        if not rows:
            return 0
        message = "Job Hunter · Échéances conférences (14 jours)\n\n" + "\n\n".join(
            f"{row['deadline']} · {row['title']}" for row in rows
        )
        if not telegram.send_message(message):
            raise ValueError("Envoi Telegram impossible. Les échéances pourront être renvoyées.")
        with db:
            db.executemany("UPDATE conference_calls SET notified_deadline=? WHERE kind=? AND url=?",
                           ((row["deadline"], row["kind"], row["url"]) for row in rows))
        return len(rows)


def run_scan(*, dry_run: bool, notify: bool) -> int:
    if os.environ.get("JOBHUNTER_DEMO") == "1":
        print("La collecte externe est désactivée en mode démo.")
        return 1
    try:
        year = target_year()
        path = database()
        if dry_run:
            calls, errors = collect(year)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with FileLock(str(path) + ".scan.lock", timeout=1):
                calls, errors = collect(year)
                save(calls, path)
        print(f"Veille {year} · {len(calls)} appel(s) ou annonce(s) récupéré(s).")
        if errors:
            print("Sources indisponibles : " + ", ".join(errors))
        if notify and not dry_run:
            print(f"{notify_due(path, year, date.today())} échéance(s) envoyée(s) sur Telegram.")
        return int(bool(errors))
    except Timeout:
        print("Une veille conférences est déjà en cours.")
        return 1
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"Veille conférences indisponible : {exc}")
        return 1
