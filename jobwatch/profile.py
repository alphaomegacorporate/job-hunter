"""Explainable CV fit scoring derived from the supplied English CV."""
from __future__ import annotations

import re
import unicodedata

import config

# Only skills actually stated in the CV are used to score applications.
PROFILE_SKILL_WEIGHTS = {
    "react": 10, "react native": 11, "expo": 4, "next.js": 7,
    "typescript": 6, "javascript": 5, "node.js": 8, "express": 5,
    "php": 6, "laravel": 9, "docker": 4, "ci/cd": 5, "jenkins": 3,
    "mysql": 3, "rest api": 5, "swagger": 3, "openapi": 3, "nginx": 2,
    "oracle cloud": 2, "secure coding": 4, "api security": 5,
    "burp suite": 3, "nmap": 2, "sqlmap": 2, "kali linux": 2,
    "cybersecurity": 5, "cyber security": 5, "cybersécurité": 5,
    "appsec": 4, "zero trust": 3, "mobile": 4, "full-stack": 5,
}
ROLE_EXCLUSIONS = [
    "engineering manager", "manager", "director", "data analyst", "data scientist",
    "data engineer", "data platform", "analytics", "compliance", "finance", "financial",
    "sales", "marketing", "compensation", "accounting", "customer support", "support engineer",
    "service desk", "administrator", "admin", "instructor", "interviewer", "task designer",
    "writer", "screenwriter", "editor", "newsletter", "rater", "transcription", "volunteer",
    "fire prevention", "power systems", "wordpress", "hubspot", "servicenow", "power bi",
    "c++", "c#", "golang", "java", "spring boot", ".net", "dotnet", "salesforce", "machine learning", "inference",
]
HARD_TITLE_EXCLUSIONS = ["flutter", "internship", "intern", "alternance"]
ROLE_PATTERN = re.compile(
    r"\b(developer|engineer|programmer|développeur|developpeur|pentester)\b|"
    r"\b(full[ -]?stack|front[ -]?end|back[ -]?end|web|mobile|appsec)\b|"
    r"\b(cybersecurity|cyber security|application security|security)\s+(analyst|engineer|consultant|specialist)\b",
    re.I,
)
SENIORITY = ["senior", "staff", "principal", "lead", "head of", "manager", "architect"]


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def clean_imported_title(title: str) -> str:
    """Remove common search-result UI fragments accidentally scraped into titles."""
    clean = re.split(r"\s+(?:place of work|workload|contract type|is this job relevant|posted on|published on)\s*:?", title, maxsplit=1, flags=re.I)[0]
    clean = re.sub(r"^last (?:year|month)\s+", "", clean, flags=re.I)
    clean = re.sub(r"\s+\d{1,3}\s*[-–]\s*\d{1,3}\s*%\s*$", "", clean)
    return " ".join(clean.split()).strip(" -|·") or title.strip()


def _has(text: str, term: str) -> bool:
    normalized, keyword = fold(text), fold(term)
    return bool(re.search(r"(?<!\w)" + re.escape(keyword) + r"(?!\w)", normalized))


def has_hard_title_exclusion(title: str) -> bool:
    if any(_has(title, term) for term in HARD_TITLE_EXCLUSIONS):
        return True
    # "Stage 3" can be an engineering level label; ordinary "Stage Developer"
    # and internship titles remain excluded.
    return _has(title, "stage") and not re.search(r"\bstage\s*\d+\b", fold(title))


def skill_hits(text: str) -> list[str]:
    return [skill for skill in PROFILE_SKILL_WEIGHTS if _has(text, skill)]


def candidate_compatibility(title: str, summary: str = "", zones: str = "") -> tuple[int, str]:
    """Return a 0–100 heuristic match percentage and human-readable evidence.

    Points: role family (0–35), matching CV skills (0–45), level (0–12),
    and target geography (0–8). This is a transparent ranking heuristic, not
    a probability of being hired.
    """
    evidence = f"{title} {summary} {zones}"
    if has_hard_title_exclusion(title):
        return 0, "Titre exclu (stage/Flutter/seniority hors cible)"
    if any(_has(title, word) for word in ROLE_EXCLUSIONS):
        return 0, "Famille de poste hors cible CV"
    if not ROLE_PATTERN.search(title):
        return 0, "Intitulé sans rôle développement/cyber ciblé"

    title_role = any(_has(title, term) for term in ("full-stack", "full stack", "frontend", "front-end", "backend", "back-end", "mobile developer", "mobile engineer", "react native", "react developer", "react engineer", "next.js developer", "next.js engineer", "laravel developer", "laravel engineer", "node.js developer", "node.js engineer", "web developer", "développeur", "pentester"))
    role_points = 35 if title_role else 27
    hits = skill_hits(evidence)
    tracks = {
        "Web / Mobile": {"react", "react native", "expo", "next.js", "typescript", "javascript", "mobile", "full-stack"},
        "Backend": {"node.js", "express", "php", "laravel", "rest api", "swagger", "openapi"},
        "AppSec / Cyber": {"secure coding", "api security", "burp suite", "nmap", "sqlmap", "kali linux", "cybersecurity", "cyber security", "cybersécurité", "appsec", "zero trust"},
    }
    track_scores = {name: sum(PROFILE_SKILL_WEIGHTS[s] for s in hits if s in skills) for name, skills in tracks.items()}
    primary_track = max(track_scores, key=track_scores.get) if track_scores else "Web / Mobile"
    # Give the strongest relevant specialization most of the skill contribution;
    # skills from unrelated tracks cannot dilute a focused match.
    skill_points = min(45, round(max(track_scores.values(), default=0) * 1.7 + min(6, max(0, len(hits) - 1) * 2)))

    level_points = 12
    senior_hits = [level for level in SENIORITY if _has(title, level)]
    if senior_hits:
        role_points = max(22, role_points - 8)
        level_points -= 10
    years = [int(value) for value in re.findall(r"\b(\d{1,2})\s*\+?\s+years?\b", fold(summary))]
    if years:
        requested = max(years)
        if requested >= 6: level_points = 0
        elif requested >= 4: level_points = min(level_points, 5)
        elif requested >= 3: level_points = min(level_points, 8)

    target_zones = zones or evidence
    if any(_has(target_zones, x) for x in ("luxembourg", "france", "belgique", "belgium", "suisse", "switzerland", "portugal", "espagne", "spain", "italie", "italy", "canada", "europe", "remote", "worldwide", "teletravail", "work from anywhere")):
        location_points = 8
    elif not zones:
        location_points = 4  # Location absent: neutral, not an automatic rejection.
    else:
        location_points = 0

    total = min(100, role_points + skill_points + level_points + location_points)
    reasons = [f"Track principal {primary_track}", f"Rôle {role_points}/35", f"Compétences CV {skill_points}/45 ({', '.join(hits[:6]) or 'aucune détectée'})", f"Niveau {level_points}/12", f"Zone {location_points}/8"]
    return total, " · ".join(reasons)


def candidate_match(title: str, summary: str = "", *, legacy_without_description: bool = False) -> bool:
    del legacy_without_description  # Kept for compatibility with callers from old CSV migrations.
    score, _ = candidate_compatibility(title, summary)
    return score >= config.MIN_PROFILE_MATCH


EXPLICIT_FREELANCE = ["freelance", "independent", "contractor", "contract role", "contract position", "b2b", "tjm"]


def classify_type(title: str, summary: str = "") -> str:
    text = fold(f"{title} {summary}")
    return "FREELANCE" if any(term in text for term in EXPLICIT_FREELANCE) else "EMPLOI / CDI"


def candidate_score(title: str, zones: str, opp_type: str) -> tuple[int, str]:
    # Existing opportunity score remains for sort priority; CV fit is separate.
    points: list[tuple[str, int]] = [("Rôle ciblé", 4)]
    if "Luxembourg" in zones: points.append(("Luxembourg", 6))
    if opp_type == "FREELANCE": points.append(("Freelance", 4))
    if "Remote" in zones or "Worldwide" in zones: points.append(("Remote", 2))
    hits = skill_hits(title)
    if hits: points.append(("Compétences CV", min(2 * len(hits), 6)))
    if any(term in fold(title) for term in ("senior", "lead", "head of")): points.append(("Niveau senior", -2))
    return max(0, sum(value for _, value in points)), ", ".join(f"{label} {value:+d}" for label, value in points)
