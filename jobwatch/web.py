"""Local-only dashboard for browsing collected jobs and reports."""
from __future__ import annotations

import argparse
import base64
import csv
import io
import json
import logging
import os
import platform
import sqlite3
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import date, datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse, urlsplit

import config
from . import application_store, backup, source_history
from .normalize import job_id
from .profile import candidate_compatibility, candidate_score, classify_type, clean_imported_title, skill_hits
from .linkedin import search_links
from .application_pack import PACKS, PACK_DOCUMENTS, build_pack, prepare_pack, resolve_pack_directory
from .followups import FOLLOWUP_STATUSES, add_business_days, calendar_export

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).with_name("static")
REPORTS = config.APP_HOME / "rapports"
MASTER = config.STATE_DIR / "opportunites_master.csv"
APPLICATIONS = config.STATE_DIR / "applications.json"
LEGACY = config.STATE_DIR / "opportunites_berlin.csv"
RUN_LOCK = threading.Lock()
RUN_STATE = {"running": False, "last_finished": "", "last_status": "Prêt", "last_output": ""}
LOG = logging.getLogger("jobwatch.web")
DEMO = os.getenv("JOBHUNTER_DEMO") == "1"


def _main_location(row: dict[str, str]) -> tuple[str, str]:
    zones = row.get("zones_detectees") or row.get("locations") or "International / Non précisé"
    context = " ".join((zones, row.get("locations", ""), row.get("title", "")))
    priorities = {"Luxembourg": 0, "France": 1, "Belgique": 1, "Suisse": 1, "Portugal": 1, "Espagne": 1, "Italie": 1, "Europe": 2, "Canada": 3, "Remote": 4, "Worldwide": 5}
    normalized = []
    city_zones = {"dällikon": "Suisse", "zurich": "Suisse", "geneva": "Suisse", "basel": "Suisse", "bern": "Suisse", "lausanne": "Suisse", "lugano": "Suisse", "luxembourg city": "Luxembourg", "brussels": "Belgique", "bruxelles": "Belgique", "paris": "France", "lisbon": "Portugal", "lisbonne": "Portugal", "madrid": "Espagne", "barcelona": "Espagne", "barcelone": "Espagne", "milan": "Italie", "montreal": "Canada", "montréal": "Canada", "toronto": "Canada"}
    folded_context = context.lower()
    for city, country in city_zones.items():
        if city in folded_context and country not in normalized:
            normalized.append(country)
    for zone in zones.split(","):
        zone = zone.strip()
        if zone.startswith("International /") and normalized:
            continue
        if zone.lower() in {"belgium"}: zone = "Belgique"
        elif zone.lower() in {"switzerland"}: zone = "Suisse"
        elif zone.lower() == "spain": zone = "Espagne"
        elif zone.lower() == "italy": zone = "Italie"
        elif zone.lower() in {"teletravail", "télétravail"}: zone = "Remote"
        if zone and zone not in normalized: normalized.append(zone)
    main = min(normalized, key=lambda z: priorities.get(z, 6)) if normalized else "International / Non précisé"
    return main, ", ".join(normalized)


def read_jobs() -> list[dict[str, str]]:
    path = MASTER if MASTER.exists() else LEGACY
    if not path.exists(): return []
    delimiter = ";" if path == MASTER else ","
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=delimiter)
            legacy_master_schema = path == MASTER and "record_origin" not in (reader.fieldnames or [])
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        LOG.warning("Lecture du CSV impossible: %s", exc)
        return []
    jobs = []
    seen = set()
    for row in rows:
        stored_title = row.get("title", "")
        title = clean_imported_title(stored_title)
        main, zones = _main_location(row)
        has_saved_fit = row.get("cv_match_percent", "").isdigit()
        if has_saved_fit:
            fit_percent = int(row["cv_match_percent"])
            fit_reasons = row.get("cv_match_reasons", "")
        else:
            fit_percent, fit_reasons = candidate_compatibility(title, row.get("summary", ""), zones)
        if fit_percent < config.MIN_PROFILE_MATCH:
            continue
        record_id = row.get("id") or job_id(title, row.get("link", ""))
        if record_id in seen: continue
        seen.add(record_id)
        if path == LEGACY or not has_saved_fit:
            opp_type = classify_type(title, row.get("summary", ""))
            score, score_details = candidate_score(title, zones, opp_type)
            adem = bool("Luxembourg" in zones and opp_type == "EMPLOI / CDI" and any(word in title.lower() for word in config.ADEM_TITLE_KEYWORDS))
        else:
            opp_type, score, score_details, adem = row.get("type", "EMPLOI / CDI"), row.get("score", "0"), row.get("score_details", ""), bool(row.get("adem_label"))
        matched_skills = row.get("cv_match_skills", "") or ", ".join(skill_hits(title))
        refresh_draft = title != stored_title or not row.get("cv_match_skills", "")
        jobs.append({
            "id": record_id, "title": title, "source": row.get("source", ""),
            "company": row.get("company", ""), "source_category": row.get("source_category", config.JOB_SOURCE_CATEGORIES.get(row.get("source", ""), "Employeur direct")),
            "matched_track": row.get("matched_track", ""), "fast_track_label": row.get("fast_track_label", ""),
            "freshness_tag": row.get("freshness_tag", ""), "relocation_status": row.get("relocation_status", ""),
            "relocation_explicit": row.get("relocation_explicit", ""), "adem_status": row.get("adem_status", ""),
            "link": row.get("link", ""), "type": opp_type,
            "score": str(score), "score_details": score_details,
            "cv_match_percent": str(fit_percent), "cv_match_reasons": fit_reasons,
            "cv_match_skills": matched_skills,
            "lieu_principal": (row.get("lieu_principal") if row.get("lieu_principal") and not row.get("lieu_principal", "").startswith("International /") else main), "zones_detectees": zones,
            "adem_label": row.get("adem_label", "") or ("Eligible ADEM (Metier en penurie)" if adem else ""), "published": row.get("published", ""),
            "date_found": row.get("date_found", ""), "contact_emails": row.get("contact_emails", ""),
            "email_subject": (f"Candidature — {title}" if refresh_draft else row.get("email_subject", "")), "email_draft": ("" if refresh_draft else row.get("email_draft", "")),
            "is_historical": path == LEGACY or legacy_master_schema or row.get("record_origin", "").upper() == "HISTORIQUE",
        })
    return jobs


def reports_data() -> list[dict[str, str]]:
    if not REPORTS.exists(): return []
    items = []
    for path in sorted(REPORTS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if path.is_file() and path.suffix.lower() in {".csv", ".pdf"}:
            items.append({"name": path.name, "kind": path.suffix[1:].upper(), "size": f"{path.stat().st_size / 1024:.0f} Ko", "modified": datetime.fromtimestamp(path.stat().st_mtime).strftime("%d/%m/%Y %H:%M")})
    return items


def read_applications() -> dict[str, dict[str, Any]]:
    return application_store.read(APPLICATIONS)


def save_applications(records: dict[str, dict[str, Any]]) -> None:
    application_store.write(APPLICATIONS, records)


def _allowed_host(value: str) -> bool:
    if not value or any(part in value for part in ("/", "\\", "?", "#", "@", "%")) or any(c.isspace() for c in value):
        return False
    try:
        authority = urlsplit("//" + value)
        port = authority.port
    except ValueError:
        return False
    allowed = {"localhost", "127.0.0.1", "::1"}
    allowed.update(name.strip().casefold() for name in os.getenv("JOBHUNTER_ALLOWED_HOSTS", "").split(",") if name.strip())
    name = authority.hostname or ""
    if name not in allowed:
        return False
    canonical = f"[{name}]" if ":" in name else name
    return value.casefold() == (f"{canonical}:{port}" if port is not None else canonical)


def _run_cli(*args: str, timeout: int) -> subprocess.CompletedProcess:
    entry = ["--cli"] if getattr(sys, "frozen", False) else [str(ROOT / "job_hunter.py")]
    return subprocess.run(
        [sys.executable, *entry, *args],
        cwd=config.APP_HOME,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        encoding="utf-8", errors="replace", capture_output=True, timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )


def _start_collection(source: str | None = None) -> bool:
    if not RUN_LOCK.acquire(blocking=False): return False
    RUN_STATE.update(running=True, last_status="Collecte en cours", last_output="")
    def task() -> None:
        try:
            args = ("--source", source) if source else ()
            proc = _run_cli(*args, timeout=900)
            RUN_STATE.update(last_status="Terminé" if proc.returncode == 0 else "Terminé avec une erreur", last_output=(proc.stdout + "\n" + proc.stderr)[-12000:])
        except Exception as exc:
            RUN_STATE.update(last_status="Erreur de collecte", last_output=str(exc))
        finally:
            RUN_STATE.update(running=False, last_finished=datetime.now().astimezone().isoformat(timespec="minutes"))
            RUN_LOCK.release()
    threading.Thread(target=task, daemon=True).start()
    return True


def _start_dashboard_scan(label: str, *args: str) -> bool:
    if not RUN_LOCK.acquire(blocking=False): return False
    RUN_STATE.update(running=True, last_status=label, last_output="")
    def task() -> None:
        try:
            proc = _run_cli(*args, timeout=600)
            RUN_STATE.update(last_status="Terminé" if proc.returncode == 0 else "Terminé avec une erreur", last_output=(proc.stdout + "\n" + proc.stderr)[-12000:])
        except Exception as exc:
            RUN_STATE.update(last_status="Erreur de collecte", last_output=str(exc))
        finally:
            RUN_STATE.update(running=False, last_finished=datetime.now().astimezone().isoformat(timespec="minutes"))
            RUN_LOCK.release()
    threading.Thread(target=task, daemon=True).start()
    return True


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        LOG.info("%s - %s", self.address_string(), fmt % args)

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or not _allowed_host(hosts[0]):
            self.send_error(403, "Hôte non autorisé")
            return False
        return True

    def _json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/jobs":
            jobs = read_jobs()
            self._json({"jobs": jobs, "count": len(jobs), "using_legacy": MASTER.exists() is False and LEGACY.exists()})
        elif parsed.path == "/api/reports": self._json({"reports": reports_data()})
        elif parsed.path == "/api/applications": self._json({"applications": read_applications()})
        elif parsed.path == "/diagnostic.json":
            from .telegram import is_configured

            try:
                application_store.read(APPLICATIONS, strict=True)
                application_data = "lisible" if APPLICATIONS.is_file() else "absente"
            except (OSError, ValueError):
                application_data = "illisible"
            data = json.dumps({
                "system": platform.system(), "python": platform.python_version(),
                "packaged": bool(getattr(sys, "frozen", False)),
                "state_writable": os.access(config.STATE_DIR, os.W_OK),
                "application_data": application_data, "telegram_configured": is_configured(),
            }, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="diagnostic-job-hunter.json"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/applications.ics":
            data = calendar_export(read_applications())
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="relances-job-hunter.ics"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif parsed.path == "/api/prospects":
            from .prospecting import DB_PATH as PROSPECT_DB, COUNTRIES, prospect_stats, read_prospects
            params = parse_qs(parsed.query)
            country = params.get("country", [""])[0].upper()[:2]
            rows = read_prospects(PROSPECT_DB, country_code=country, limit=1000)
            self._json({"prospects": rows, "stats": prospect_stats(PROSPECT_DB), "attribution": "© OpenStreetMap contributors", "countries": COUNTRIES})
        elif parsed.path == "/api/conferences":
            from . import conferences

            try:
                year = conferences.target_year()
                rows = conferences.list_calls(conferences.database(), year)
            except (OSError, sqlite3.Error, ValueError):
                self._json({"message": "La veille conférences est indisponible. Vérifie les réglages et le dossier de données."}, 503)
                return
            self._json({"conferences": rows, "year": year, "today": date.today().isoformat(), "demo": DEMO})
        elif parsed.path == "/applications.csv":
            records = read_applications()
            jobs = {job["id"]: job for job in read_jobs()}
            fields = ["job_id", "status", "title", "company", "type", "location", "cv_match_percent", "adem", "source", "link", "updated_at", "next_followup_date", "followup_count", "recruiter_name", "recruiter_role", "recruiter_email", "recruiter_channel", "last_contact", "notes", "followup_draft"]
            output = io.StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=fields, delimiter=";", extrasaction="ignore")
            writer.writeheader()
            for ident, record in records.items():
                job, contact = jobs.get(ident, {}), record.get("recruiter_contact", {})
                row = {"job_id": ident, "status": record.get("status", ""), "title": record.get("title") or job.get("title", ""),
                       "company": job.get("company") or job.get("source", ""), "type": job.get("type", ""),
                       "location": job.get("lieu_principal", ""), "cv_match_percent": job.get("cv_match_percent", ""),
                       "adem": job.get("adem_label", ""), "source": job.get("source", ""), "link": record.get("link") or job.get("link", ""),
                       "updated_at": record.get("updated_at", ""), "next_followup_date": record.get("next_followup_date", ""),
                       "followup_count": record.get("followup_count", 0), "recruiter_name": contact.get("name", ""),
                       "recruiter_role": contact.get("role", ""), "recruiter_email": contact.get("email", ""),
                       "recruiter_channel": contact.get("channel", ""), "last_contact": contact.get("last_contact", ""),
                       "notes": record.get("notes", ""), "followup_draft": record.get("followup_draft", "")}
                for key, value in row.items():
                    text = str(value or "")
                    if text.lstrip().startswith(("=", "+", "-", "@")): row[key] = "'" + text
                writer.writerow(row)
            data = ("\ufeff" + output.getvalue()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="candidatures_suivi.csv"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers(); self.wfile.write(data)
        elif parsed.path == "/api/profile":
            cv_path = Path(config.CANDIDATE_CV_PATH) if config.CANDIDATE_CV_PATH else None
            self._json({"name": config.CANDIDATE_NAME, "email": config.CANDIDATE_EMAIL, "phone": config.CANDIDATE_PHONE, "linkedin": config.CANDIDATE_LINKEDIN, "github": config.CANDIDATE_GITHUB, "website": config.CANDIDATE_WEBSITE, "cv_available": bool(cv_path and cv_path.is_file()), "cv_name": cv_path.name if cv_path and cv_path.is_file() else ""})
        elif parsed.path == "/api/status":
            from .source_catalog import active_boards, read_catalog
            active_ats = active_boards(dry_run=True)
            self._json({**RUN_STATE, "demo": DEMO, "sources": len(config.JOB_SITES), "rss": len(config.RSS_FEEDS), "apis": len(config.API_SOURCES),
                        "ats": len(active_ats), "ats_catalog": len(read_catalog()),
                        "luxembourg_ats": sum(item.get("priority_zone") == "Luxembourg" for item in active_ats),
                        "ats_limit": config.ATS_SCAN_LIMIT, "html": len(config.HTML_TARGETS), "min_profile_match": config.MIN_PROFILE_MATCH})
        elif parsed.path == "/api/sources":
            history = source_history.read()
            configured = {target["name"] for target in config.HTML_TARGETS}
            configured |= {api["name"] for api in config.API_SOURCES}
            configured |= {board["name"] for board in config.ATS_BOARDS}
            configured |= {"We Work Remotely", "Remotive", "Jobicy"}
            from .source_catalog import active_boards, read_catalog
            active_ats = active_boards(dry_run=True)
            self._json({"sources": [{**item, "category": item.get("category", "Portail d'emploi"), "active": item["name"] in configured, "history": history.get(item["name"]), "note": config.JOB_SOURCE_NOTES.get(item["name"], "Connecteur non activé : ajouter un flux, une API ou des sélecteurs vérifiés.")} for item in config.JOB_SITES], "rss": len(config.RSS_FEEDS), "apis": len(config.API_SOURCES), "ats": len(active_ats), "ats_catalog": len(read_catalog()), "luxembourg_ats": sum(item.get("priority_zone") == "Luxembourg" for item in active_ats), "html": len(config.HTML_TARGETS), "linkedin_guest": config.LINKEDIN_GUEST_ENABLED})
        elif parsed.path == "/api/linkedin-searches":
            self._json({"searches": search_links(), "guest_enabled": config.LINKEDIN_GUEST_ENABLED})
        elif parsed.path.startswith("/packs/"):
            candidate = (PACKS / unquote(parsed.path.removeprefix("/packs/"))).resolve()
            if not candidate.is_relative_to(PACKS.resolve()) or candidate.name not in PACK_DOCUMENTS or not candidate.is_file():
                self.send_error(404); return
            body = candidate.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{candidate.name}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        elif parsed.path.startswith("/reports/"):
            name = Path(unquote(parsed.path.removeprefix("/reports/"))).name
            path = REPORTS / name
            if not path.is_file() or path.suffix not in {".pdf", ".csv"}:
                self.send_error(404); return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf" if path.suffix == ".pdf" else "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers(); self.wfile.write(data)
        elif parsed.path == "/profile/cv":
            path = Path(config.CANDIDATE_CV_PATH) if config.CANDIDATE_CV_PATH else None
            if not path or not path.is_file(): self.send_error(404, "CV non configuré"); return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            filename_ascii = path.name.encode("ascii", "replace").decode("ascii")
            self.send_header("Content-Disposition", f"attachment; filename=\"{filename_ascii}\"; filename*=UTF-8''{quote(path.name)}")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers(); self.wfile.write(data)
        else:
            if parsed.path == "/": self.path = "/index.html"
            super().do_GET()

    def do_POST(self) -> None:
        host = self.headers.get("Host", "")
        origins = self.headers.get_all("Origin") if hasattr(self.headers, "get_all") else [self.headers.get("Origin")]
        if origins not in ([f"http://{host}"], [f"https://{host}"]):
            self.send_error(403, "Origine invalide")
            return
        parsed = urlparse(self.path)
        if DEMO and parsed.path in {"/api/run", "/api/prospects/scan", "/api/conferences/scan"}:
            self._json({"message": "Les collectes externes sont désactivées pendant la démonstration."}, 403)
            return
        if parsed.path == "/api/conferences/scan":
            if not _start_dashboard_scan("Veille conférences en cours", "--conference-scan"):
                self._json({"message": "Une collecte est déjà en cours."}, 409)
                return
            self._json({"ok": True}, 202)
            return
        if parsed.path in {"/api/conferences/action", "/api/conferences/add"}:
            from . import conferences

            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192:
                    raise ValueError("Requête vide ou trop volumineuse.")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Requête de conférence invalide.")
                path = conferences.database()
                if parsed.path.endswith("/add"):
                    conferences.add_manual(path, payload)
                elif not conferences.set_status(path, str(payload.get("kind", "")), str(payload.get("url", "")),
                                                str(payload.get("status", ""))):
                    self._json({"message": "Appel introuvable."}, 404)
                    return
            except ValueError as exc:
                self._json({"message": str(exc)}, 400)
                return
            except (OSError, sqlite3.Error):
                self._json({"message": "Impossible d’enregistrer cet appel."}, 503)
                return
            self._json({"ok": True})
            return
        if parsed.path in {"/api/backup/export", "/api/backup/preview", "/api/backup/restore"}:
            try:
                exporting = parsed.path.endswith("/export")
                limit = 4096 if exporting else backup.MAX_ARCHIVE * 4 // 3 + 8192
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= limit:
                    raise ValueError("Requête vide ou trop volumineuse.")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Requête de sauvegarde invalide.")
                password = payload.get("password")
                if exporting:
                    with application_store.lock(APPLICATIONS):
                        records = backup.portable_records(application_store.read(APPLICATIONS, strict=True), PACKS)
                    data = backup.encrypt(records, password)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Disposition", 'attachment; filename="job-hunter.jhbackup"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    archive = payload.get("archive")
                    if not isinstance(archive, str):
                        raise ValueError("Sélectionnez une sauvegarde.")
                    try:
                        data = base64.b64decode(archive, validate=True)
                    except ValueError as exc:
                        raise ValueError("Format de sauvegarde invalide.") from exc
                    records = backup.decrypt(data, password)
                    self._json(backup.merge(APPLICATIONS, records, apply=parsed.path.endswith("/restore")))
            except ValueError as exc:
                self._json({"message": str(exc)}, 400)
            except OSError:
                self._json({"message": "Les candidatures sont indisponibles. Réessayez après la collecte."}, 409)
            return
        if parsed.path in {"/api/prospects/scan", "/api/prospects/action"}:
            try:
                length = max(0, min(int(self.headers.get("Content-Length", "0")), 8192))
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict): raise ValueError("Requête invalide")
                if parsed.path.endswith("/scan"):
                    country = str(payload.get("country_code", "LU")).upper().strip()
                    from .prospecting import COUNTRIES
                    if country not in COUNTRIES:
                        self._json({"ok": False, "message": "Code pays non pris en charge."}, 400); return
                    if not _start_dashboard_scan("Scan de prospects en cours", "--prospect-scan", "--prospect-country", country):
                        self._json({"ok": False, "message": "Une collecte est déjà en cours."}, 409); return
                    self._json({"ok": True, "message": f"Scan prospects démarré pour {country}."}, 202); return
                from .prospecting import DB_PATH as PROSPECT_DB, update_prospect
                ident, status = str(payload.get("prospect_id", "")), str(payload.get("status", ""))
                if not ident or status not in {"qualified", "contacted", "client", "not_relevant", "do_not_contact", "new"}:
                    self.send_error(400, "Action prospect invalide"); return
                if not update_prospect(ident, status=status, path=PROSPECT_DB):
                    self.send_error(404, "Prospect introuvable"); return
                self._json({"ok": True})
            except (ValueError, OSError, json.JSONDecodeError):
                self.send_error(400, "Requête invalide")
            return
        if parsed.path == "/api/applications":
            try:
                length = max(0, min(int(self.headers.get("Content-Length", "0")), 16384))
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    self.send_error(400, "Requête invalide"); return
                job_id, status = str(payload.get("job_id", "")), str(payload.get("status", ""))
                action = str(payload.get("action", ""))
                if job_id and action in {"save_followup_draft", "mark_followup_sent", "set_followup_date"}:
                    with application_store.lock(APPLICATIONS):
                        records = application_store.read(APPLICATIONS, strict=True)
                        record = records.get(job_id)
                        if not isinstance(record, dict):
                            self.send_error(404, "Candidature introuvable"); return
                        now = datetime.now().astimezone()
                        if action == "save_followup_draft":
                            draft = str(payload.get("followup_draft", ""))
                            if len(draft) > 12000: self.send_error(400, "Brouillon trop long"); return
                            record["followup_draft"] = draft
                        elif action == "set_followup_date":
                            value = payload.get("next_followup_date")
                            if record.get("status") not in FOLLOWUP_STATUSES or not isinstance(value, str):
                                self.send_error(400, "Date de relance invalide"); return
                            record["next_followup_date"] = date.fromisoformat(value).isoformat()
                            record.pop("last_followup_reminder_date", None)
                        else:
                            record["last_followup_sent_at"] = now.isoformat(timespec="minutes")
                            record["followup_count"] = int(record.get("followup_count", 0)) + 1
                            record["next_followup_date"] = add_business_days(now.date(), 5).isoformat()
                            record.pop("last_followup_reminder_date", None)
                        record["updated_at"] = now.isoformat(timespec="minutes")
                        save_applications(records)
                    self._json({"ok": True, "applications": records})
                    return
                if not job_id or status not in {"À examiner", "Candidature préparée", "Candidature envoyée", "Entretien", "Refus", "Favori"}:
                    self.send_error(400, "Statut ou offre invalide"); return
                with application_store.lock(APPLICATIONS):
                    records = application_store.read(APPLICATIONS, strict=True)
                    if status == "À examiner": records.pop(job_id, None)
                    else:
                        record = records.get(job_id, {})
                        previous_status = record.get("status")
                        tracked_job = next((item for item in read_jobs() if item["id"] == job_id), {})
                        now = datetime.now().astimezone()
                        record.update(status=status, updated_at=now.isoformat(timespec="minutes"),
                                      title=tracked_job.get("title", record.get("title", "")),
                                      link=tracked_job.get("link", record.get("link", "")))
                        if status in {"Candidature envoyée", "Candidature préparée"} and (status != previous_status or not record.get("next_followup_date")):
                            record["next_followup_date"] = add_business_days(now.date(), 5).isoformat()
                            record["followup_count"] = int(record.get("followup_count", 0))
                        records[job_id] = record
                    save_applications(records)
                self._json({"ok": True, "applications": records})
            except (ValueError, OSError, json.JSONDecodeError):
                self.send_error(400, "Requête invalide")
            return
        if parsed.path in {"/api/packs", "/api/packs/save"}:
            try:
                length = max(0, min(int(self.headers.get("Content-Length", "0")), 65536))
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict): raise ValueError("invalid payload")
                ident = str(payload.get("job_id", ""))
                job = next((item for item in read_jobs() if item["id"] == ident), None)
                with application_store.lock(APPLICATIONS):
                    records = application_store.read(APPLICATIONS, strict=True)
                    if not job:
                        saved = records.get(ident)
                        if saved is None:
                            self.send_error(404, "Offre introuvable"); return
                        job = {**saved, "id": ident, "title": saved.get("title") or "Candidature importée"}
                    record = records.setdefault(ident, {})
                    pack_dir = resolve_pack_directory(record.get("pack_directory"), PACKS)
                    if parsed.path == "/api/packs":
                        recreate = pack_dir is None or not pack_dir.is_dir()
                        if recreate:
                            paths = prepare_pack(job, PACKS, overwrite=False)
                            pack_dir = Path(paths["directory"]).resolve()
                        drafts = record.get("pack_drafts") or {}
                        links = build_pack(job)
                        documents = {}
                        for name in PACK_DOCUMENTS:
                            file = pack_dir / name
                            if file.is_symlink():
                                raise ValueError("Document de pack invalide.")
                            if not file.is_file() or (recreate and name in drafts):
                                file.write_text(drafts.get(name, links[name]), encoding="utf-8")
                            documents[name] = file.read_text(encoding="utf-8")
                        record["pack_directory"] = pack_dir.name
                        record.pop("pack_files", None)
                        now = datetime.now().astimezone()
                        current_status = record.get("status", "")
                        next_status = current_status if current_status in {"Candidature envoyée", "Entretien", "Refus"} else "Candidature préparée"
                        record.update(status=next_status, title=job.get("title", ""), link=job.get("link", ""),
                                      followup_count=int(record.get("followup_count", 0)))
                        if next_status != current_status:
                            record["updated_at"] = now.isoformat(timespec="minutes")
                        record.setdefault("updated_at", now.isoformat(timespec="minutes"))
                        if next_status == "Candidature préparée":
                            record.setdefault("next_followup_date", add_business_days(now.date(), 5).isoformat())
                        save_applications(records)
                        base_url = "/packs/" + quote(pack_dir.name) + "/"
                        self._json({"ok": True, "files": documents, "downloads": {name: base_url + quote(name) for name in PACK_DOCUMENTS},
                                    "linkedin_recruiter_search": links["linkedin_recruiter_search"], "career_site": links["career_site"],
                                    "applications": records})
                    else:
                        if pack_dir is None or not pack_dir.is_dir(): self.send_error(400, "Dossier invalide"); return
                        files = payload.get("files", {})
                        if not isinstance(files, dict) or any(
                            name not in PACK_DOCUMENTS or not isinstance(content, str) or len(content) > 30000
                            or (pack_dir / name).is_symlink() for name, content in files.items()
                        ):
                            raise ValueError("Documents invalides.")
                        for name, content in files.items():
                            (pack_dir / name).write_text(content, encoding="utf-8")
                        record.setdefault("pack_drafts", {}).update(files)
                        record["pack_directory"] = pack_dir.name
                        record.pop("pack_files", None)
                        contact = payload.get("recruiter_contact", {})
                        if isinstance(contact, dict):
                            record["recruiter_contact"] = {key: str(contact.get(key, ""))[:200] for key in ("name", "role", "email", "channel", "last_contact")}
                        record["notes"] = str(payload.get("notes", record.get("notes", "")))[:4000]
                        record["updated_at"] = datetime.now().astimezone().isoformat(timespec="minutes")
                        save_applications(records)
                        self._json({"ok": True, "applications": records})
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                self.send_error(400, "Requête invalide")
            return
        if parsed.path != "/api/run": self.send_error(404); return
        source = parse_qs(parsed.query).get("source", [""])[0].strip()
        known_sources = {item["name"] for item in config.API_SOURCES + config.ATS_BOARDS + config.HTML_TARGETS}
        known_sources |= {"We Work Remotely", "Remotive", "Jobicy", "LinkedIn"}
        known_sources |= {"RemoteOK", "Arbeitnow"}
        if source and source not in known_sources:
            self._json({"ok": False, "message": "Source inconnue ou non activée."}, 400); return
        if not _start_collection(source or None): self._json({"ok": False, "message": "Une collecte est déjà en cours."}, 409); return
        self._json({"ok": True, "message": "Collecte démarrée."}, 202)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Interface web locale Job Hunter")
    parser.add_argument("--host", default="127.0.0.1", help="adresse d'écoute (par défaut, accès local uniquement)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    if DEMO:
        parser.epilog = "Données fictives dans un dossier temporaire."
    args = parser.parse_args(argv)
    if DEMO and args.host != "127.0.0.1":
        parser.error("La démonstration écoute uniquement sur 127.0.0.1.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{server.server_port}"
    LOG.info("Job Hunter prêt : %s", url)
    if not args.no_browser:
        import webbrowser
        bundled_linux = getattr(sys, "frozen", False) and sys.platform.startswith("linux")
        if bundled_linux:
            library_path = os.environ.pop("LD_LIBRARY_PATH", None)
            if "LD_LIBRARY_PATH_ORIG" in os.environ:
                os.environ["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH_ORIG"]
        try:
            webbrowser.open(url)
        finally:
            if bundled_linux:
                if library_path is None:
                    os.environ.pop("LD_LIBRARY_PATH", None)
                else:
                    os.environ["LD_LIBRARY_PATH"] = library_path
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__": main()
