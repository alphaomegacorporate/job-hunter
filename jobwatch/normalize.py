"""Canonical fields, relevance filtering, scoring, and stable deduplication."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import config
from .profile import candidate_compatibility, candidate_match, has_hard_title_exclusion, skill_hits

EUROPEAN = {"Luxembourg", "France", "Belgique", "Suisse", "Portugal", "Espagne", "Italie", "Europe"}
PRIORITY = {"Luxembourg": 0, "France": 1, "Belgique": 1, "Suisse": 1, "Portugal": 1, "Espagne": 1, "Italie": 1, "Europe": 2, "Canada": 3, "Remote": 4, "Worldwide": 5, "International / Non précisé": 6}


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    tracking = {"ref", "refid", "source", "fbclid", "gclid", "mc_cid", "mc_eid", "trk", "position", "pagenum", "trackingid"}
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith("utm_") and k.lower() not in tracking]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query), ""))


def job_id(title: str, link: str, company: str = "", location: str = "") -> str:
    canonical_url = normalize_url(link)
    identity = canonical_url or f"{fold(company).strip()}|{fold(location).strip()}"
    raw = f"{fold(title).strip()}|{identity}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _contains(text: str, keyword: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(fold(keyword)) + r"(?!\w)", fold(text)) is not None


def normalize_job(raw: dict[str, str]) -> dict[str, str | int | bool]:
    title, summary = raw.get("title", "").strip(), raw.get("summary", "").strip()
    text = f"{title} {summary}"
    folded = fold(text)
    title_folded = fold(title)

    if not candidate_match(title, summary):
        return {}

    # Reject clear training roles globally; seniority exclusions apply to the actual title.
    if has_hard_title_exclusion(title):
        return {}
    if not any(_contains(text, word) for word in config.INCLUDE_KEYWORDS):
        return {}

    published = raw.get("published", "")
    is_stale = False
    published_age_hours: float | None = None
    ghost_signal = any(_contains(text, phrase) for phrase in (
        "position filled", "job filled", "no longer accepting applications",
        "vacancy closed", "expired", "role has been filled", "poste pourvu", "offre expirée",
    ))
    if published and config.MAX_JOB_AGE_DAYS:
        try:
            try:
                parsed_date = datetime.fromisoformat(published.replace("Z", "+00:00"))
            except ValueError:
                parsed_date = parsedate_to_datetime(published)
            if parsed_date.tzinfo is None: parsed_date = parsed_date.replace(tzinfo=timezone.utc)
            age = datetime.now(timezone.utc) - parsed_date.astimezone(timezone.utc)
            published_age_hours = max(0.0, age.total_seconds() / 3600)
            is_stale = age > timedelta(days=config.MAX_JOB_AGE_DAYS)
        except (ValueError, TypeError, OverflowError):
            pass  # Unparseable dates are kept and surfaced as unknown.
    if is_stale and config.EXCLUDE_STALE_JOBS:
        return {}

    # A consultant title is not automatically freelance; require a contract signal.
    freelance_signals = ["freelance", "independent contractor", "contractor", "contract role", "contract position", "contract opportunity", "b2b", "tjm", "self-employed", "mission freelance", "mission en freelance", "consulting mission"]
    salaried_signals = ["full-time", "full time", "permanent", "cdi", "employee", "salary", "salaried"]
    is_freelance = any(_contains(text, word) for word in freelance_signals)
    if not is_freelance and not any(_contains(text, word) for word in salaried_signals):
        # Generic "contract" is useful only when coupled with a technical contract context.
        is_freelance = _contains(text, "contract") and any(x in folded for x in ["day rate", "daily rate", "tjm", "outside ir35", "b2b"])
    opp_type = "FREELANCE" if is_freelance else "EMPLOI / CDI"

    zones: list[str] = []
    # Longer phrases first, preserve canonical labels, and avoid substring matches.
    for source, canonical in config.TARGET_COUNTRIES.items():
        if _contains(text, source) and canonical not in zones:
            zones.append(canonical)
    if not zones:
        zones = ["International / Non précisé"]
    zone_order = sorted(zones, key=lambda z: (PRIORITY.get(z, 6), z))
    main = zone_order[0]
    match_percent, match_reasons = candidate_compatibility(title, summary, ", ".join(zone_order))
    if match_percent < config.MIN_PROFILE_MATCH:
        return {}

    score_parts: list[tuple[str, int]] = []
    if "Luxembourg" in zones: score_parts.append(("Luxembourg", 7))
    if is_freelance: score_parts.append(("Freelance", 4))
    if any(x in zones for x in ("Remote", "Worldwide")): score_parts.append(("Remote / worldwide", 3))
    if any(x in folded for x in ("visa", "relocation", "sponsorship", "adem", "work permit")): score_parts.append(("Mobilité / visa", 3))
    stack_terms = ["react", "next.js", "nextjs", "react native", "laravel", "node.js", "nodejs", "cybersecurity", "cybersécurité", "pentest", "appsec", "docker", "ci/cd", "typescript"]
    hits = [term for term in stack_terms if _contains(text, term)]
    if hits: score_parts.append(("Compétences", min(len(hits), 5)))
    if any(_contains(title, x) for x in ["senior", "lead", "head of"]): score_parts.append(("Niveau senior", -2))
    freshness_bonus = 5 if published_age_hours is not None and published_age_hours <= 48 else 3 if published_age_hours is not None and published_age_hours <= 168 else 0
    if freshness_bonus: score_parts.append(("Fraîcheur", freshness_bonus))
    score = max(0, min(30, sum(v for _, v in score_parts)))

    is_lux = "Luxembourg" in zones
    job_family = any(_contains(text, k) for k in config.ADEM_TITLE_KEYWORDS)
    adem = bool(is_lux and opp_type == "EMPLOI / CDI" and job_family)
    emails = sorted(set(re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, re.I)))
    relocation_signals = [word for word in ("visa", "relocation", "sponsorship", "work permit", "remote", "worldwide", "teletravail", "télétravail") if _contains(text, word)]
    freelance_detected = [word for word in config.FREELANCE_KEYWORDS if _contains(text, word)]
    seniority_warning = any(_contains(title, word) for word in ("senior", "lead", "head of", "manager", "staff", "principal"))
    relocation_explicit = any(_contains(text, word) for word in ("visa sponsorship", "visa", "relocation", "work permit", "remote worldwide", "worldwide"))
    restrictive = any(_contains(text, word) for word in ("must reside in", "must live in", "eu citizenship required", "on-site only", "100% on-site", "security clearance required", "native speaker only"))
    remote_positive = any(_contains(text, word) for word in ("remote", "fully remote", "remote friendly", "worldwide", "work from anywhere", "télétravail", "teletravail"))
    relocation_status = ("Restriction géographique probable" if restrictive else
                         "Relocation / Visa / Remote Friendly" if relocation_explicit or remote_positive else
                         "Local / Hybrid (À vérifier)")
    fast_track = bool(published_age_hours is not None and published_age_hours < 24 and (
        match_percent >= 75 or "Luxembourg" in zones or is_freelance or relocation_explicit
    ))
    freshness_tag = ("Périmée / à vérifier" if is_stale or ghost_signal else
                     "Moins de 48 h" if published_age_hours is not None and published_age_hours <= 48 else
                     "Moins de 7 jours" if published_age_hours is not None and published_age_hours <= 168 else
                     "Date inconnue" if published_age_hours is None else "Ancienne / à vérifier")
    source_name = raw.get("source", "")
    source_category = "LinkedIn" if "linkedin" in source_name.casefold() else config.JOB_SOURCE_CATEGORIES.get(source_name, "Employeur direct")
    return {
        "id": job_id(title, raw.get("link", ""), raw.get("company", ""), main), "type": opp_type, "score": score,
        "cv_match_percent": match_percent, "cv_match_reasons": match_reasons,
        "cv_match_skills": ", ".join(skill_hits(text)),
        "score_details": ", ".join(f"{k} {v:+d}" for k, v in score_parts),
        "lieu_principal": main, "zones_detectees": ", ".join(zone_order),
        "adem": adem, "adem_eligible": adem, "adem_label": "Eligible ADEM (Metier en penurie)" if adem else "",
        "adem_status": "ADEM : Métier en pénurie — Procédure accélérée potentielle" if adem else "",
        "relocation_signals": ", ".join(relocation_signals), "freelance_signals": ", ".join(freelance_detected),
        "seniority_warning": seniority_warning, "is_stale": is_stale,
        "is_ghost": ghost_signal, "published_age_hours": round(published_age_hours, 1) if published_age_hours is not None else "",
        "freshness_bonus": freshness_bonus, "freshness_tag": freshness_tag,
        "fast_track": fast_track, "fast_track_label": "FAST-TRACK (< 24h)" if fast_track else "",
        "matched_track": next((part.removeprefix("Track principal ") for part in match_reasons.split(" · ") if part.startswith("Track principal ")), ""),
        "relocation_explicit": relocation_explicit, "relocation_status": relocation_status,
        "match_pct": match_percent, "matched_skills": ", ".join(skill_hits(text)),
        "published_date": published,
        "contact_emails": ", ".join(emails),
        "published": raw.get("published", ""), "title": title, "company": raw.get("company", ""), "source": raw.get("source", ""),
        "source_category": source_category,
        "link": normalize_url(raw.get("link", "")), "summary": summary,
    }


def sort_key(job: dict) -> tuple:
    return (PRIORITY.get(str(job["lieu_principal"]), 6), 0 if job["type"] == "FREELANCE" else 1, -int(job["score"]), str(job["title"]).lower())
