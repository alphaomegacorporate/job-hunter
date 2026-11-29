"""Business-day follow-up reminders for locally tracked applications."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone

import config

FOLLOWUP_STATUSES = {"Candidature envoyée", "Candidature préparée"}


def add_business_days(start: date, days: int) -> date:
    current = start
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def followup_date(record: dict) -> date | None:
    if record.get("status") not in FOLLOWUP_STATUSES:
        return None
    try:
        if target := record.get("next_followup_date"):
            return date.fromisoformat(str(target))
        return add_business_days(date.fromisoformat(str(record.get("updated_at", ""))[:10]), 5)
    except ValueError:
        return None


def due_followups(applications: dict, today: date | None = None) -> list[tuple[str, dict]]:
    current = today or date.today()
    due: list[tuple[str, dict]] = []
    for ident, record in applications.items():
        if not isinstance(record, dict):
            continue
        target = followup_date(record)
        if target and target <= current and record.get("last_followup_reminder_date") != current.isoformat():
            due.append((ident, record))
    return due


def _calendar_line(line: str) -> bytes:
    chunks = []
    segment = bytearray()
    for char in line:
        encoded = char.encode("utf-8")
        if len(segment) + len(encoded) > 75:
            chunks.append(bytes(segment))
            segment = bytearray(b" ")
        segment.extend(encoded)
    chunks.append(bytes(segment))
    return b"\r\n".join(chunks)


def calendar_export(records: dict) -> bytes:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Job Hunter//Relances//FR", "CALSCALE:GREGORIAN"]
    for ident, record in records.items():
        target = followup_date(record)
        if target is None:
            continue
        uid = hashlib.sha256(ident.encode("utf-8")).hexdigest()
        title = str(record.get("title") or "Candidature").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        title = "\\n".join(title.splitlines())
        title = "".join(char for char in title if char >= " " and char != "\x7f")
        lines.extend(("BEGIN:VEVENT", f"UID:{uid}@job-hunter.local", f"DTSTAMP:{stamp}",
                      f"DTSTART;VALUE=DATE:{target.strftime('%Y%m%d')}", f"SUMMARY:Relance - {title}",
                      "TRANSP:TRANSPARENT", "END:VEVENT"))
    lines.append("END:VCALENDAR")
    return b"\r\n".join(map(_calendar_line, lines)) + b"\r\n"


def build_followup_message(job: dict, recruiter_name: str = "") -> tuple[str, str]:
    """Build an editable, evidence-light follow-up without sending it."""
    title = str(job.get("title", "l’offre"))
    company = str(job.get("company") or job.get("source") or "votre équipe")
    greeting = f"Bonjour {recruiter_name}," if recruiter_name.strip() else "Bonjour,"
    skills = [value.strip() for value in str(job.get("cv_match_skills", "")).split(",") if value.strip()][:3]
    value = ", ".join(skills) if skills else "mon expérience en développement web et APIs"
    adem = ""
    if job.get("adem_label") and "luxembourg" in str(job.get("zones_detectees", "")).casefold():
        adem = (" Pour un poste luxembourgeois relevant d’un métier en pénurie, la procédure accélérée ADEM peut être une piste à vérifier avec l’employeur "
                "pour les ressortissants de pays tiers.")
    subject = f"Suivi de candidature — {title}"
    body = (f"{greeting}\n\n"
            f"Je me permets de revenir vers vous au sujet du poste « {title} » chez {company}. "
            f"Je reste intéressé par cette opportunité; mon expérience en {value} pourrait contribuer aux besoins de l’équipe. "
            "Je serais disponible pour échanger et répondre à vos questions."
            f"{adem}\n\nMerci pour votre temps.\n\nCordialement,\n{config.CANDIDATE_NAME or '[Votre nom]'}")
    return subject, body
