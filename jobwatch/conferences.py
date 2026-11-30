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
import unicodedata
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
REGIONS = ("cameroon", "africa", "international")
FORMATS = ("onsite", "remote", "hybrid")
CAMEROON_CITIES = {"douala", "yaounde", "bafoussam", "bamenda", "buea", "garoua", "maroua", "kribi"}
AFRICAN_COUNTRIES = frozenset("""
algeria|algerie|angola|benin|botswana|burkina faso|burundi|cabo verde|cap vert|cape verde|
central african republic|republique centrafricaine|chad|tchad|comoros|comores|congo|dr congo|
democratic republic of the congo|republique democratique du congo|republic of the congo|
cote divoire|ivory coast|djibouti|egypt|egypte|equatorial guinea|guinee equatoriale|eritrea|
eswatini|ethiopia|ethiopie|gabon|gambia|gambie|ghana|guinea|guinee|guinea bissau|guinee bissau|
kenya|lesotho|liberia|libya|libye|madagascar|malawi|mali|mauritania|mauritanie|mauritius|
maurice|morocco|maroc|mozambique|namibia|namibie|niger|nigeria|rwanda|sao tome and principe|
sao tome et principe|senegal|seychelles|sierra leone|somalia|somalie|south africa|afrique du sud|
south sudan|soudan du sud|sudan|soudan|tanzania|tanzanie|togo|tunisia|tunisie|uganda|ouganda|
zambia|zambie|zimbabwe
""".replace("\n", "").split("|"))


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
    region: str = ""
    attendance: str = ""
    languages: str = ""
    note: str = ""


def curated_calls(year: int) -> list[Call]:
    if year != 2027:
        return []
    return [
        Call("https://womeninaicameroon.org/icia-2027/startups?lang=fr",
             "ICIA 2027 · Week-end startups innovantes", "pitch", "Women in AI Cameroon",
             "2027-02-13", "2027-02-20", "Yaoundé, Cameroun", "startup, innovation",
             region="cameroon", attendance="hybrid",
             note="Formulaire accessible depuis le site en français. Sélection nationale à Yaoundé ou en ligne. Finale startup en Indonésie."),
        Call("https://chaireunesco-aptd.org/3e-colloque-international-pluridisciplinaire-sur-le-theme-jeunesse-et-futurs-du-developpement-du-continent-africain/",
             "Jeunesse et futurs du développement du continent africain", "speaker", "Chaire UNESCO de Prospective",
             "2027-01-31", "2027-05-17", "Bouaké, Côte d’Ivoire", "transformation numérique, jeunesse",
             region="africa", attendance="hybrid", languages="fr,en",
             note="Communication scientifique ; résumé demandé dans les deux langues. Frais applicables aussi en ligne."),
        Call("https://www.elearning-africa.com/conference2027/FR/programme_themes",
             "eLearning Africa 2027 · Appel à propositions", "speaker", "eLearning Africa",
             "2026-12-18", "2027-05-26", "Lomé, Togo", "edtech, IA, formation",
             region="africa", attendance="onsite", languages="fr,en",
             note="Vol, hébergement et inscription à financer par les intervenants."),
        Call("https://vc4a.com/blue-invest/blueinvest-africa-2027/?lang=fr",
             "BlueInvest Africa 2027 · Pitch investisseurs", "pitch", "BlueInvest Africa / VC4A",
             "2026-12-31", location="Luanda, Angola", topic="économie bleue, investissement",
             region="africa", attendance="onsite", languages="fr,en",
             note="Pour les entreprises africaines enregistrées dont le projet relève de l’économie bleue."),
        Call("https://atexpoafrica.com/at-spark-africa/",
             "AT SPARK AFRICA 2027 · Concours de startups", "pitch", "AT EXPO AFRICA",
             "2027-01-31", "2027-06-03", "Dakar, Sénégal", "technologies d’assistance, startup",
             region="africa", attendance="onsite",
             note="Dispositif ouvert aux jeunes entreprises africaines du secteur. Langue du pitch à vérifier."),
        Call("https://devoxx.fr/presenter",
             "Devoxx France 2027 · Appel à présentations", "speaker", "Devoxx France",
             "2027-01-10", "2027-04-07", "Paris, France", "développement, architecture",
             region="international", attendance="onsite", languages="fr,en"),
        Call(NAIROBI_SPEAKER, "Africa Tech Summit Nairobi · Appel à speakers", "speaker", "Africa Tech Summit",
             event_date="2027-02-10", location="Nairobi, Kenya", topic="fintech, startup, investissement",
             region="africa", attendance="onsite"),
        Call(NAIROBI_PITCH, "Africa Tech Summit Nairobi · Investment Showcase", "pitch", "Africa Tech Summit",
             event_date="2027-02-10", location="Nairobi, Kenya", topic="fintech, startup, investissement",
             region="africa", attendance="onsite", note="Présence à Nairobi requise pour les startups sélectionnées."),
    ]


def _region(country: str, city: str) -> str:
    def normalize(value: str) -> str:
        value = unicodedata.normalize("NFKD", value.replace("-", " ")).encode("ascii", "ignore").decode().casefold()
        return re.sub(r"[^a-z ]", "", value).strip()

    country = normalize(country)
    if country in {"cameroun", "cameroon", "cm"} or (not country and normalize(city) in CAMEROON_CITIES):
        return "cameroon"
    if country in AFRICAN_COUNTRIES:
        return "africa"
    return "international" if country else ""


def _languages(value: str) -> str:
    return ",".join(dict.fromkeys(re.findall(r"(?<![a-z])[a-z]{2}(?![a-z])", value.lower())))[:80]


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
            online = row.get("online")
            attendance = ("hybrid" if location else "remote") if online is True else ("onsite" if online is False else "")
            calls.append(Call(url, title[:250], "speaker", "Confs.tech", _iso(row.get("cfpEndDate")),
                              event_date, location[:150], topic,
                              region=_region(str(row.get("country") or ""), str(row.get("city") or "")),
                              attendance=attendance, languages=_languages(str(row.get("locales") or ""))))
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

    calls = {(row.kind, row.url): row for row in curated_calls(year)}
    errors = []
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
                region TEXT NOT NULL DEFAULT '', attendance TEXT NOT NULL DEFAULT '',
                languages TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
                notified_deadline TEXT NOT NULL DEFAULT '', PRIMARY KEY (kind, url)
            );
        """)
        fields = ("region", "attendance", "languages", "note")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(conference_calls)")}
        if any(field not in columns for field in fields):
            with db:
                db.execute("BEGIN IMMEDIATE")
                columns = {row["name"] for row in db.execute("PRAGMA table_info(conference_calls)")}
                for field in fields:
                    if field not in columns:
                        db.execute(f"ALTER TABLE conference_calls ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
    except sqlite3.Error:
        db.close()
        raise
    return db


def database() -> Path:
    return config.DATA_DIR / "conferences.sqlite3"


def save(calls: list[Call], path: Path) -> None:
    with closing(_db(path)) as db, db:
        db.executemany("""
            INSERT INTO conference_calls (url, kind, title, source, deadline, event_date, location, topic,
                                          region, attendance, languages, note)
            VALUES (:url, :kind, :title, :source, :deadline, :event_date, :location, :topic,
                    :region, :attendance, :languages, :note)
            ON CONFLICT(kind, url) DO UPDATE SET title=excluded.title, source=excluded.source,
                deadline=excluded.deadline, event_date=excluded.event_date,
                location=excluded.location, topic=COALESCE(NULLIF(excluded.topic, ''), conference_calls.topic),
                region=COALESCE(NULLIF(excluded.region, ''), conference_calls.region),
                attendance=COALESCE(NULLIF(excluded.attendance, ''), conference_calls.attendance),
                languages=COALESCE(NULLIF(excluded.languages, ''), conference_calls.languages),
                note=COALESCE(NULLIF(excluded.note, ''), conference_calls.note)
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
    location = str(payload.get("location", "")).strip()[:150]
    city, _, country = location.rpartition(",")
    region = payload.get("region") or _region(country if city else "", city or location)
    attendance = payload.get("attendance", "")
    if region not in ("", *REGIONS) or attendance not in ("", *FORMATS):
        raise ValueError("Zone ou format invalide.")
    save([Call(url, title[:250], kind, "Ajout manuel", deadline, event_date,
               location, region=region, attendance=attendance,
               languages=_languages(str(payload.get("languages", ""))))], path)


def _priority(row: dict) -> tuple:
    region = row["region"]
    if region == "cameroon":
        access = 0
    elif row["attendance"] in {"remote", "hybrid"}:
        access = 1
    else:
        access = {"africa": 2, "international": 3}.get(region, 4)
    languages = row["languages"].split(",")
    language = 0 if "fr" in languages else (1 if not row["languages"] else 2)
    return access, language, row["deadline"] or "9999-12-31", row["title"].casefold()


def list_calls(path: Path, year: int) -> list[dict]:
    if not path.exists():
        return []
    with closing(_db(path)) as db:
        rows = db.execute("""
            SELECT url, kind, title, source, deadline, event_date, location, topic, status, region,
                   attendance, languages, note
            FROM conference_calls
            WHERE event_date = '' OR substr(event_date, 1, 4) = ?
        """, (str(year),)).fetchall()
    return sorted(map(dict, rows), key=_priority)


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
