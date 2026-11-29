"""Generate editable, per-opportunity application preparation packs."""
from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath
from urllib.parse import urlencode

import config

PACKS = config.APP_HOME / "packs"
PACK_DOCUMENTS = ("pitch_et_lettre.md", "resume_cv_highlights.md", "fiche_entretien.md")


def resolve_pack_directory(reference: object, root: Path) -> Path | None:
    if not isinstance(reference, str) or not reference:
        return None
    # Older versions stored an absolute path, possibly from a different OS.
    name = PureWindowsPath(reference).name
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,125}", name):
        return None
    candidate = (root / name).resolve()
    return candidate if candidate.parent == root.resolve() and candidate.name == name else None


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value[:64] or "opportunite"


def _skills(job: dict) -> list[str]:
    return [item.strip() for item in str(job.get("cv_match_skills", job.get("matched_skills", ""))).split(",") if item.strip()][:7]


def _context(job: dict) -> tuple[str, str, str, str]:
    return (
        str(job.get("title", "Offre à préciser")),
        str(job.get("company") or job.get("source") or "l’équipe de recrutement"),
        str(job.get("lieu_principal") or job.get("zones_detectees") or "lieu à confirmer"),
        str(job.get("link", "")),
    )


def build_pack(job: dict) -> dict[str, str]:
    """Create the requested Markdown files as strings without writing them."""
    title, company, place, link = _context(job)
    skills = _skills(job)
    skill_line = ", ".join(skills) if skills else "développement web/mobile, APIs et qualité logicielle (à adapter à l’offre)"
    freelance = str(job.get("type", "")) == "FREELANCE"
    lux = "luxembourg" in (place + " " + str(job.get("zones_detectees", ""))).casefold()
    adem = bool(job.get("adem") or job.get("adem_eligible") or job.get("adem_label")) and lux
    if freelance:
        pitch = (f"# Proposition de prestation — {title}\n\nBonjour,\n\n"
                 f"Je vous propose mon accompagnement pour **{title}** chez **{company}** ({place}). "
                 f"Mon adéquation porte notamment sur : **{skill_line}**.\n\n"
                 "Je peux prendre en charge un périmètre de bout en bout : cadrage technique, réalisation, intégration, tests et documentation, avec une attention particulière à la maintenabilité et à la sécurité des API. "
                 "Je suis disponible pour échanger rapidement sur les livrables, le rythme et les contraintes de démarrage.\n\n"
                 f"Offre : {link}\n\nCordialement,\n{config.CANDIDATE_NAME or '[Votre nom]'}\n")
    else:
        adem_paragraph = ("\nLe poste relève potentiellement d’un métier en pénurie au Luxembourg. La procédure accélérée ADEM peut dispenser l’employeur du test du marché de l’emploi pour un ressortissant de pays tiers, sous réserve de la classification effective du poste et des règles en vigueur.\n" if adem else "")
        pitch = (f"# Candidature — {title}\n\nBonjour,\n\n"
                 f"Je souhaite vous proposer ma candidature au poste de **{title}** chez **{company}**, basé à **{place}**. "
                 f"Mon expérience et mes compétences correspondent notamment à **{skill_line}**.\n\n"
                 "Je peux contribuer à la conception et à la livraison de fonctionnalités web/mobile et d’API, en portant une attention particulière à la qualité, aux tests et à la sécurité. Je serais heureux d’échanger sur vos priorités et sur la façon dont mon expérience peut y répondre.\n"
                 f"{adem_paragraph}\nOffre : {link}\n\nCordialement,\n{config.CANDIDATE_NAME or '[Votre nom]'}\n")
    highlights = [f"- **{skill}** — à illustrer avec un projet ou résultat vérifiable." for skill in skills]
    if len(highlights) < 5:
        highlights.extend([
            "- Développement de fonctionnalités web et mobile de bout en bout (à compléter avec un exemple concret).",
            "- Conception et intégration d’API REST; documenter les choix de sécurité et de tests pertinents.",
            "- Automatisation de l’intégration et de la livraison continue, lorsque cela correspond à l’offre.",
        ])
    cv = ("# Points CV à remonter pour cette offre\n\n" + "\n".join(highlights[:7]) +
          "\n\n> Remplacez les indications par des réalisations exactes et mesurables; ne revendiquez aucune compétence qui ne figure pas dans votre parcours.\n")
    terms = skills or ["architecture", "tests", "sécurité applicative"]
    questions = "\n".join(f"- Comment avez-vous conçu ou validé {term} dans un contexte de production ?" for term in terms[:5])
    interview = (f"# Préparation entretien — {title}\n\n## Sujets techniques à réviser\n\n{questions}\n\n"
                 "## Points à illustrer\n\n- Un exemple concret de fonctionnalité livrée de bout en bout, avec votre rôle précis.\n- Les compromis d’architecture, tests et sécurité que vous avez réellement appliqués.\n- Une difficulté de production et la méthode utilisée pour la diagnostiquer.\n\n"
                 "## Questions à poser\n\n- Quels sont les objectifs prioritaires des 90 premiers jours ?\n- Comment l’équipe organise-t-elle les revues, tests, mises en production et retours utilisateurs ?\n- Quel est le périmètre et le processus de décision (client final, agence ou ESN) ?\n"
                 + ("- Le poste au Luxembourg relève-t-il de la procédure accélérée ADEM et quelle entité porte la démarche ?\n" if adem else "")
                 + (f"\nLien de l’offre : {link}\n" if link else ""))
    career_link = str(job.get("company_website") or job.get("career_site") or link)
    recruiter_url = "https://www.linkedin.com/search/results/people/?" + urlencode(
        {"keywords": f'("Talent Acquisition" OR Recruiter OR "IT Recruitment") "{company}"'}
    )
    return {
        "pitch_et_lettre.md": pitch,
        "resume_cv_highlights.md": cv,
        "fiche_entretien.md": interview,
        "linkedin_recruiter_search": recruiter_url,
        "career_site": career_link,
    }


def prepare_pack(job: dict, root: Path | None = None, *, overwrite: bool = True) -> dict[str, str]:
    """Write an editable pack, returning its paths and prospect links."""
    files = build_pack(job)
    base = root or PACKS
    title, company, _, _ = _context(job)
    ident = re.sub(r"[^a-f0-9]", "", str(job.get("id", "")))[:10]
    folder = resolve_pack_directory(f"{_slug(company)}-{_slug(title)[:42]}-{ident or 'offer'}", base)
    if folder is None:
        raise ValueError("Dossier de candidature invalide.")
    folder.mkdir(parents=True, exist_ok=True)
    output: dict[str, str] = {}
    for filename in PACK_DOCUMENTS:
        path = folder / filename
        if path.is_symlink():
            raise ValueError("Document de candidature invalide.")
        if overwrite or not path.exists():
            path.write_text(files[filename], encoding="utf-8")
        output[filename] = str(path)
    output["directory"] = str(folder)
    output["linkedin_recruiter_search"] = files["linkedin_recruiter_search"]
    output["career_site"] = files["career_site"]
    return output


def load_job(job_id: str, master: Path | None = None) -> dict[str, str] | None:
    """Load one persisted opportunity by ID from the master CSV."""
    import csv
    path = master or config.STATE_DIR / "opportunites_master.csv"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=";"):
            if row.get("id") == job_id:
                return row
    return None
