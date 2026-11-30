"""Command-line orchestration and persistence."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import config
from .collectors import collect_all, lookup_public_contact
from .collectors import LOG as COLLECTOR_LOG
from . import application_store, source_history
from .application_pack import load_job, prepare_pack
from .followups import due_followups, add_business_days
from .normalize import job_id, normalize_job, sort_key
from .profile import candidate_compatibility, candidate_score, classify_type, skill_hits
from .reports import summary_message, write_csv, write_pdf
from .telegram import is_configured, send_message, send_report

SEEN = config.STATE_DIR / "seen_jobs.json"
MASTER = config.STATE_DIR / "opportunites_master.csv"
REPORTS = config.APP_HOME / "rapports"
PENDING = config.STATE_DIR / "pending_notifications.json"
APPLICATIONS = config.STATE_DIR / "applications.json"
LOG = logging.getLogger("jobwatch")


def read_seen() -> set[str]:
    try:
        data = json.loads(SEEN.read_text(encoding="utf-8"))
        return set(data) if isinstance(data, list) else set()
    except FileNotFoundError:
        return set()
    except (OSError, json.JSONDecodeError) as exc:
        LOG.error("Impossible de lire %s (%s); état vide utilisé", SEEN.name, exc)
        return set()


def save_seen(ids: set[str]) -> None:
    tmp = SEEN.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(sorted(ids), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SEEN)


def _load_pending() -> list[dict[str, str]]:
    try:
        data = json.loads(PENDING.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_pending(items: list[dict[str, str]]) -> None:
    tmp = PENDING.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PENDING)


def _read_applications() -> dict:
    return application_store.read(APPLICATIONS)


def _mark_reminders_sent(due: list[tuple[str, dict]]) -> None:
    today = datetime.now().date().isoformat()
    with application_store.lock(APPLICATIONS):
        records = application_store.read(APPLICATIONS, strict=True)
        changed = False
        for ident, expected in due:
            record = records.get(ident)
            if record and all(record.get(field) == expected.get(field) for field in
                              ("status", "next_followup_date", "last_followup_sent_at")):
                record["last_followup_reminder_date"] = today
                changed = True
        if changed:
            application_store.write(APPLICATIONS, records)


def retry_pending() -> bool:
    pending = _load_pending()
    if not pending:
        return True
    remaining = []
    for item in pending:
        pdf_path, csv_path = Path(item["pdf"]), Path(item["csv"])
        if not pdf_path.exists() or not csv_path.exists() or not send_report(item["message"], pdf_path, csv_path):
            remaining.append(item)
    _save_pending(remaining)
    return not remaining


def _legacy_id(title: str, link: str) -> str:
    return hashlib.sha256(f"{title.strip().lower()}|{link.strip().lower()}".encode()).hexdigest()


def append_master(jobs: list[dict]) -> None:
    fields = ["id", "record_origin", "type", "score", "match_pct", "cv_match_percent", "matched_track", "cv_match_reasons", "matched_skills", "cv_match_skills", "score_details", "lieu_principal", "zones_detectees", "adem_status", "adem_label", "relocation_status", "relocation_signals", "relocation_explicit", "freelance_signals", "seniority_warning", "source_category", "published_date", "published_age_hours", "freshness_bonus", "freshness_tag", "fast_track", "fast_track_label", "title", "company", "source", "published", "link", "contact_emails", "email_subject", "email_draft"]
    MASTER.parent.mkdir(parents=True, exist_ok=True)
    exists = MASTER.exists() and MASTER.stat().st_size > 0
    if exists:
        with MASTER.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=";")
            old_fields = reader.fieldnames or []
            old_rows = list(reader)
        if set(fields) - set(old_fields):
            # Extend an older master schema without dropping rows or provenance.
            for old_row in old_rows:
                old_row.setdefault("record_origin", "HISTORIQUE")
            tmp_master = MASTER.with_suffix(".csv.tmp")
            with tmp_master.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";", extrasaction="ignore")
                writer.writeheader()
                writer.writerows(old_rows)
            os.replace(tmp_master, MASTER)
    migrated = []
    legacy_path = config.STATE_DIR / "opportunites_berlin.csv"
    if not exists and legacy_path.exists():
        # Preserve the existing 70-row archive when the new master is first created.
        with legacy_path.open(encoding="utf-8-sig", newline="") as legacy_stream:
            for old in csv.DictReader(legacy_stream):
                title, link = old.get("title", ""), old.get("link", "")
                zones = old.get("locations", "International / Non précisé")
                mapping = {"Belgium": "Belgique", "Switzerland": "Suisse", "Spain": "Espagne", "Italy": "Italie", "Teletravail": "Remote", "Télétravail": "Remote"}
                zones = ", ".join(mapping.get(z.strip(), z.strip()) for z in zones.split(",") if z.strip())
                cv_match, cv_reasons = candidate_compatibility(title, "", zones)
                if cv_match < config.MIN_PROFILE_MATCH:
                    continue
                main = "Luxembourg" if "Luxembourg" in zones else next((z for z in ("France", "Belgique", "Suisse", "Portugal", "Espagne", "Italie", "Europe", "Canada", "Remote", "Worldwide") if z in zones), "International / Non précisé")
                old_type = classify_type(title)
                old_score, old_score_details = candidate_score(title, zones, old_type)
                adem = "Eligible ADEM (Metier en penurie)" if main == "Luxembourg" and old_type != "FREELANCE" and any(k in title.lower() for k in config.ADEM_TITLE_KEYWORDS) else ""
                matched_skills = ", ".join(skill_hits(title))
                subject, body = draft_email({"title": title, "source": old.get("source", ""), "link": link, "cv_match_skills": matched_skills})
                migrated.append({"id": job_id(title, link), "record_origin": "HISTORIQUE", "type": old_type, "score": old_score, "cv_match_percent": cv_match, "cv_match_reasons": cv_reasons, "cv_match_skills": matched_skills, "score_details": old_score_details, "lieu_principal": main, "zones_detectees": zones, "adem_label": adem, "title": title, "source": old.get("source", ""), "published": old.get("published", ""), "link": link, "contact_emails": "", "email_subject": subject, "email_draft": body})
    with MASTER.open("a", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";", extrasaction="ignore")
        if not exists: writer.writeheader()
        if migrated: writer.writerows(migrated)
        writer.writerows({"record_origin": "LIVE", **job} for job in jobs)


def cleanup_reports(days: int) -> int:
    cutoff = datetime.now().timestamp() - max(days, 0) * 86400
    removed = 0
    REPORTS.mkdir(parents=True, exist_ok=True)
    for path in REPORTS.iterdir():
        if path.is_file() and path.stat().st_mtime < cutoff:
            path.unlink()
            removed += 1
    return removed


def draft_email(job: dict) -> tuple[str, str]:
    subject = f"Candidature — {job['title']}"
    name = config.CANDIDATE_NAME or "[Votre nom]"
    labels = {"react": "React", "react native": "React Native", "next.js": "Next.js", "typescript": "TypeScript", "javascript": "JavaScript", "node.js": "Node.js", "express": "Express", "php": "PHP", "laravel": "Laravel", "docker": "Docker", "ci/cd": "CI/CD", "jenkins": "Jenkins", "mysql": "MySQL", "rest api": "API REST", "swagger": "Swagger", "openapi": "OpenAPI", "burp suite": "Burp Suite", "nmap": "Nmap", "sqlmap": "SQLMap", "kali linux": "Kali Linux", "cybersecurity": "cybersécurité", "cyber security": "cybersécurité", "cybersécurité": "cybersécurité", "secure coding": "Secure Coding", "api security": "sécurité des API", "appsec": "AppSec", "zero trust": "Zero Trust", "expo": "Expo", "mobile": "développement mobile", "full-stack": "développement full-stack"}
    skills = [labels.get(term.strip().lower(), term.strip()) for term in str(job.get("cv_match_skills", "")).split(",") if term.strip()]
    relevant = ", ".join(skills[:6]) or "développement web et mobile et APIs REST"
    body = (f"Bonjour,\n\nJe vous contacte au sujet de l'offre « {job['title']} » publiée par {job['source']}. "
            f"Les éléments les plus proches de votre besoin dans mon parcours sont : {relevant}. "
            "J'ai notamment développé des applications web et mobiles ainsi que des APIs REST sécurisées, et mis en place des pipelines CI/CD. "
            "Je serais heureux d'échanger sur la manière dont cette expérience peut contribuer à votre équipe.\n\n"
            f"Offre : {job['link']}\n\nCordialement,\n{name}")
    if config.CANDIDATE_PHONE: body += f"\n{config.CANDIDATE_PHONE}"
    if config.CANDIDATE_EMAIL: body += f"\n{config.CANDIDATE_EMAIL}"
    for profile in (config.CANDIDATE_LINKEDIN, config.CANDIDATE_GITHUB, config.CANDIDATE_WEBSITE):
        if profile: body += f"\n{profile}"
    if config.CANDIDATE_CV_PATH: body += "\n\nMon CV est joint à ce message."
    return subject, body


def _report(jobs: list[dict], suffix: str = "") -> tuple[Path, Path]:
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M") + suffix
    REPORTS.mkdir(parents=True, exist_ok=True)
    csv_path, pdf_path = REPORTS / f"opportunites_{stamp}.csv", REPORTS / f"opportunites_{stamp}.pdf"
    write_csv(jobs, csv_path)
    write_pdf(jobs, pdf_path)
    return pdf_path, csv_path


def synthetic_jobs() -> list[dict]:
    raws = [
        {"title": "Développeur Full-Stack React / Node.js", "summary": "CDI Luxembourg, relocation et visa sponsorship; développement logiciel M1805", "source": "Données de test", "published": datetime.now().isoformat(), "link": "https://example.org/jobs/lux-fullstack"},
        {"title": "Freelance React Native Engineer", "summary": "Mission freelance remote, contrat B2B accessible en Europe", "source": "Données de test", "published": datetime.now().isoformat(), "link": "https://example.org/jobs/freelance-mobile"},
    ]
    jobs = [normalize_job(raw) for raw in raws]
    jobs = [j for j in jobs if j]
    for job in jobs:
        job["email_subject"], job["email_draft"] = draft_email(job)
    return sorted(jobs, key=sort_key)


def run(args: argparse.Namespace) -> int:
    if getattr(args, "conference_scan", False):
        from .conferences import run_scan

        return run_scan(dry_run=args.dry_run, notify=args.conference_notify)
    if source := getattr(args, "import_applications", None):
        from .backup import merge, portable_records

        try:
            if not source.is_file() or source.resolve() == APPLICATIONS.resolve():
                raise ValueError("Sélectionnez un autre fichier applications.json existant.")
            packs = args.packs_from or source.parent / "packs"
            original = application_store.read(source, strict=True)
            result = merge(APPLICATIONS, portable_records(original, packs), apply=args.apply)
        except (OSError, ValueError) as exc:
            LOG.error("Import impossible : %s", exc)
            return 1
        print(f"{result['new']} candidature(s) à importer, {result['kept']} déjà présente(s)."
              if not args.apply else f"{result['new']} candidature(s) importée(s), {result['kept']} conservée(s).")
        return 0
    if getattr(args, "prospect_stats", False):
        from .prospecting import prospect_stats
        print(json.dumps(prospect_stats(), ensure_ascii=False, indent=2))
        return 0
    if getattr(args, "prospect_scan", False):
        from .prospecting import collect_country, record_scan, upsert_prospects, verify_websites
        countries = [args.prospect_country.upper()] if args.prospect_country else config.PROSPECT_COUNTRIES
        succeeded = 0
        for country in countries:
            try:
                records = collect_country(country)
                if args.dry_run:
                    print(f"{country}: {len(records)} fiches prospects; aucune écriture ni Telegram.")
                    for record in sorted(records, key=lambda item: item["potential_score"], reverse=True)[:8]:
                        print(f"[{record['potential_score']}/100 · {record['country']} · {record['website_status']}] {record['name']} — {record['category']} · {record['city']}")
                else:
                    verify_websites(records)
                    count = upsert_prospects(records)
                    record_scan(country, len(records), count)
                    print(f"{country}: {len(records)} fiches récupérées, {count} prospects actualisés.")
                succeeded += 1
            except Exception as exc:
                LOG.error("Collecte prospects %s échouée : %s", country, exc)
                if not args.dry_run:
                    try: record_scan(country, 0, 0, str(exc))
                    except Exception: pass
        return 0 if succeeded else 1
    if getattr(args, "prospect_digest", False):
        if not args.dry_run and not is_configured():
            LOG.info("Digest Telegram désactivé : renseigner TELEGRAM_BOT_TOKEN et TELEGRAM_CHAT_ID dans .env.")
            return 0
        from .prospecting import send_daily_digest
        sent, message = send_daily_digest(dry_run=args.dry_run)
        print(message)
        if args.dry_run or "Aucun prospect" in message or "déjà réservé" in message or "Quota quotidien" in message:
            return 0
        return 0 if sent else 2
    if getattr(args, "refresh_ats_catalog", False):
        from .source_catalog import refresh_catalog
        try:
            count = refresh_catalog()
        except Exception as exc:
            LOG.error("Rafraîchissement du catalogue ATS impossible : %s", exc)
            return 1
        print(f"Catalogue ATS actualisé : {count} boards publics indexés.")
        return 0
    if getattr(args, "ats_catalog_status", False):
        from .source_catalog import CATALOG_PATH, active_boards, read_catalog
        catalog = read_catalog()
        boards = active_boards(dry_run=True)
        lux = sum(board.get("priority_zone") == "Luxembourg" for board in boards)
        print(f"Catalogue local : {len(catalog)} boards | activés pour le prochain scan : {len(boards)} | priorité Luxembourg : {lux}")
        print(f"Fichier : {CATALOG_PATH}")
        print(f"Limite ATS : {config.ATS_SCAN_LIMIT} | concurrence bornée : {config.ATS_WORKERS}")
        return 0
    if getattr(args, "prepare_pack", None):
        job = load_job(args.prepare_pack)
        if not job:
            LOG.error("Offre introuvable dans %s : %s", MASTER, args.prepare_pack)
            return 1
        paths = prepare_pack(job)
        print(f"Dossier créé : {paths['directory']}")
        for name in ("pitch_et_lettre.md", "resume_cv_highlights.md", "fiche_entretien.md"):
            print(f"- {name}: {paths[name]}")
        print(f"- Recherche recruteur: {paths['linkedin_recruiter_search']}")
        return 0
    if args.test_telegram:
        if not is_configured():
            LOG.error("Pour tester Telegram, renseigner TELEGRAM_BOT_TOKEN et TELEGRAM_CHAT_ID dans .env.")
            return 1
        jobs = synthetic_jobs()
        pdf_path, csv_path = _report(jobs, "_test")
        LOG.info("Envoi du rapport de test Telegram (%s offres)", len(jobs))
        return 0 if send_report("✅ Test JobHunter\n" + summary_message(jobs), pdf_path, csv_path) else 1

    # A previous run may have saved its reports but lost Telegram connectivity.
    telegram_enabled = is_configured()
    if telegram_enabled and not args.dry_run and not retry_pending():
        LOG.warning("Une notification Telegram reste en attente; les collectes continuent.")
    source = getattr(args, "source", None)
    if args.dry_run:
        raw_jobs = collect_all(source, allow_cache_write=False)
    else:
        source_results = source_history.SourceResults()
        COLLECTOR_LOG.addHandler(source_results)
        try:
            raw_jobs = collect_all(source, allow_cache_write=True)
        finally:
            COLLECTOR_LOG.removeHandler(source_results)
        try:
            source_history.save(source_results.results)
        except (OSError, sqlite3.Error) as exc:
            LOG.warning("Historique des sources indisponible (%s).", type(exc).__name__)
    known = read_seen()
    new_jobs: list[dict] = []
    ids = set(known)
    contact_lookups = 0
    for raw in raw_jobs:
        job = normalize_job(raw)
        if not job: continue
        legacy = _legacy_id(str(raw.get("title", job["title"])), str(raw.get("link", job["link"])))
        if job["id"] in ids or legacy in known: continue
        ids.add(str(job["id"]))
        if not args.dry_run and not job["contact_emails"] and contact_lookups < config.CONTACT_LOOKUPS_PER_RUN:
            job["contact_emails"] = ", ".join(lookup_public_contact(str(job["link"])))
            contact_lookups += 1
            import time
            time.sleep(config.CONTACT_LOOKUP_DELAY_SECONDS)
        job["email_subject"], job["email_draft"] = draft_email(job)
        new_jobs.append(job)
    new_jobs.sort(key=sort_key)
    print(f"Collectées: {len(raw_jobs)} | Nouvelles pertinentes: {len(new_jobs)}")
    for job in new_jobs:
        adem = f" | {job['adem_label']}" if job["adem_label"] else ""
        print(f"[{job['lieu_principal']} | {job['type']} | priorité {job['score']} | CV {job['cv_match_percent']}%]{adem} {job['title']}\n  {job['source']} — {job['link']}\n  Correspondance : {job['cv_match_reasons']}")
    if args.dry_run:
        print("Dry-run : aucun fichier persistant modifié, aucune notification envoyée.")
        return 0
    applications = _read_applications()
    reminders = due_followups(applications)
    if reminders:
        print(f"Relances à faire : {len(reminders)}")
    if new_jobs:
        pdf_path, csv_path = _report(new_jobs)
        append_master(new_jobs)
        if telegram_enabled:
            message = summary_message(new_jobs, reminders)
            pending = _load_pending()
            pending.append({"message": message, "pdf": str(pdf_path), "csv": str(csv_path)})
            _save_pending(pending)
        # Persist after local artifacts and any retry metadata have been safely written.
        save_seen(ids)
        print(f"Rapports créés: {pdf_path} et {csv_path}; cumulatif: {MASTER}")
        if telegram_enabled:
            if not retry_pending():
                LOG.error("Rapports enregistrés et notification mise en file d'attente pour la prochaine exécution.")
                return 2
            if reminders:
                _mark_reminders_sent(reminders)
    elif reminders and telegram_enabled:
        lines = "\n".join(f"• {record.get('title', ident)} · {record.get('next_followup_date', '')}\n{record.get('link', '')}" for ident, record in reminders)
        message = "⏰ Relances de candidatures à effectuer aujourd’hui\n\n" + lines
        if send_message(message):
            _mark_reminders_sent(reminders)
        else:
            LOG.warning("Rappel Telegram non envoyé; il sera proposé à la prochaine exécution.")
    elif not args.quiet:
        print("Aucune nouvelle opportunité pertinente.")
    if args.cleanup_days is not None:
        print(f"Anciens rapports supprimés: {cleanup_reports(args.cleanup_days)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Veille d'offres internationales CDI, relocalisation et freelance")
    parser.add_argument("--dry-run", action="store_true", help="collecte et affiche sans modifier les fichiers ni notifier")
    parser.add_argument("--test-telegram", action="store_true", help="génère deux offres de test et les envoie sur Telegram")
    parser.add_argument("--cleanup-days", type=int, help="supprime les rapports plus anciens que N jours")
    parser.add_argument("--quiet", action="store_true", help="ne rien afficher quand aucun résultat nouveau n'existe")
    parser.add_argument("--source", help="limite la collecte au nom d'une source configurée (ex. --source Moovijob)")
    parser.add_argument("--prepare-pack", metavar="JOB_ID", help="génère les fichiers de préparation pour une offre du CSV maître")
    parser.add_argument("--refresh-ats-catalog", action="store_true", help="télécharge le répertoire public de boards ATS (une fois, à renouveler périodiquement)")
    parser.add_argument("--ats-catalog-status", action="store_true", help="affiche la taille du catalogue ATS local et les priorités actives")
    parser.add_argument("--import-applications", type=Path, metavar="FICHIER", help="prévisualise l'import de candidatures existantes")
    parser.add_argument("--packs-from", type=Path, metavar="DOSSIER", help="dossier des packs liés aux candidatures importées")
    parser.add_argument("--apply", action="store_true", help="confirme l'import après prévisualisation")
    prospect_group = parser.add_mutually_exclusive_group()
    prospect_group.add_argument("--prospect-scan", action="store_true", help="collecte et qualifie des prospects d’entreprises dans les pays configurés")
    prospect_group.add_argument("--prospect-digest", action="store_true", help="envoie au maximum cinq prospects qualifiés dans un digest Telegram journalier")
    prospect_group.add_argument("--prospect-stats", action="store_true", help="affiche l’état et le quota de la prospection")
    parser.add_argument("--prospect-country", help="limite --prospect-scan à un code ISO configuré (ex. LU, BE, FR)")
    parser.add_argument("--conference-scan", action="store_true", help="actualise la veille des conférences et appels à pitch")
    parser.add_argument("--conference-notify", action="store_true", help="envoie les échéances des conférences à préparer sur Telegram")
    args = parser.parse_args(argv)
    if args.conference_notify and not args.conference_scan:
        parser.error("--conference-notify nécessite --conference-scan")
    if (args.apply or args.packs_from) and not args.import_applications:
        parser.error("--apply et --packs-from nécessitent --import-applications")
    if args.cleanup_days is not None and args.cleanup_days < 0:
        parser.error("--cleanup-days doit être positif ou nul")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
