"""Business-day follow-up reminders for locally tracked applications."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import config


def add_business_days(start: date, days: int) -> date:
    current = start
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def due_followups(applications: dict, today: date | None = None) -> list[tuple[str, dict]]:
    current = today or date.today()
    due: list[tuple[str, dict]] = []
    for ident, record in applications.items():
        if not isinstance(record, dict) or record.get("status") not in {"Candidature envoyée", "Candidature préparée"}:
            continue
        target = str(record.get("next_followup_date", ""))
        if not target:
            updated = str(record.get("updated_at", ""))[:10]
            try:
                target = add_business_days(date.fromisoformat(updated), 5).isoformat()
            except ValueError:
                continue
        if target <= current.isoformat() and record.get("last_followup_reminder_date") != current.isoformat():
            due.append((ident, record))
    return due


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
