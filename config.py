"""Runtime configuration. Secrets are read from .env or the process environment."""
from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _desktop_home() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        location = os.getenv("LOCALAPPDATA")
        return (Path(location) if location else home / "AppData" / "Local") / "JobHunter"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Job Hunter"
    location = os.getenv("XDG_DATA_HOME")
    data_home = Path(location) if location else home / ".local" / "share"
    if not data_home.is_absolute():
        data_home = home / ".local" / "share"
    return data_home / "job-hunter"


_default_home = _desktop_home() if getattr(sys, "frozen", False) else BASE_DIR
APP_HOME = (_default_home / Path(os.getenv("JOBHUNTER_HOME", ".")).expanduser()).resolve()
DATA_DIR = APP_HOME / "data"


def _load_dotenv() -> None:
    path = APP_HOME / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_dotenv()

STATE_DIR = (APP_HOME / os.getenv("JOBHUNTER_STATE_DIR", ".")).resolve()

ATS_SCAN_LIMIT = max(6, int(os.getenv("ATS_SCAN_LIMIT", "1000")))
ATS_WORKERS = max(1, min(16, int(os.getenv("ATS_WORKERS", "8"))))
PROSPECT_OVERPASS_URL = os.getenv("PROSPECT_OVERPASS_URL", "https://overpass-api.de/api/interpreter")
PROSPECT_COUNTRIES = [item.strip().upper() for item in os.getenv("PROSPECT_COUNTRIES", "LU").split(",") if item.strip()]
PROSPECT_SCAN_LIMIT = max(100, min(10000, int(os.getenv("PROSPECT_SCAN_LIMIT", "3000"))))
PROSPECT_DAILY_MAX = max(0, min(5, int(os.getenv("PROSPECT_DAILY_MAX", "5"))))
PROSPECT_MIN_SCORE = max(0, min(100, int(os.getenv("PROSPECT_MIN_SCORE", "55"))))
PROSPECT_WEBSITE_CHECK_LIMIT = max(0, min(100, int(os.getenv("PROSPECT_WEBSITE_CHECK_LIMIT", "30"))))

TARGET_COUNTRIES = {
    "luxembourg": "Luxembourg", "france": "France", "belgique": "Belgique",
    "belgium": "Belgique", "suisse": "Suisse", "switzerland": "Suisse",
    "portugal": "Portugal", "espagne": "Espagne", "spain": "Espagne",
    "italie": "Italie", "italy": "Italie", "canada": "Canada",
    "europe": "Europe", "remote": "Remote", "teletravail": "Remote",
    "worldwide": "Worldwide", "work from anywhere": "Worldwide",
}
FREELANCE_KEYWORDS = ["freelance", "indépendant", "independant", "contractor", "contract", "mission", "tjm", "b2b", "self-employed", "consultant"]
INCLUDE_KEYWORDS = [
    "full-stack", "fullstack", "full stack", "front-end", "frontend", "back-end", "backend",
    "mobile", "react", "next.js", "nextjs", "react native", "node.js", "nodejs", "laravel",
    "php", "typescript", "javascript", "cybersecurity", "cybersécurité", "pentest", "pentester",
    "appsec", "security", "docker", "ci/cd", "devops",
]
EXCLUDE_KEYWORDS = ["flutter", "stage", "internship", "alternance", "principal", "staff", "architect", "director", "vp of engineering"]
RSS_FEEDS = [
    "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
    "https://remotive.com/remote-jobs/software-dev/feed",
    "https://jobicy.com/feed/newjobs",
]
# Public JSON APIs; each source is isolated so one outage never stops collection.
API_SOURCES = [
    {"name": "RemoteOK", "url": "https://remoteok.com/api", "kind": "remoteok"},
    {"name": "Arbeitnow", "url": "https://www.arbeitnow.com/api/job-board-api", "kind": "arbeitnow"},
]
# Public ATS job-board endpoints (one board per employer, no credentials).
# Add/remove employers here; the company value is the slug from their careers URL.
ATS_BOARDS = [
    {"name": "OpenAI (Ashby)", "kind": "ashby", "company": "openai"},
    {"name": "Ashby (Ashby)", "kind": "ashby", "company": "ashby"},
    {"name": "Anthropic (Greenhouse)", "kind": "greenhouse", "company": "anthropic"},
    {"name": "GitLab (Greenhouse)", "kind": "greenhouse", "company": "gitlab"},
    {"name": "Mozilla (Greenhouse)", "kind": "greenhouse", "company": "mozilla"},
    {"name": "Flex (Lever)", "kind": "lever", "company": "Flex"},
]
# Public search/listing pages with source-specific query paths. The adapter accepts
# JSON-LD JobPosting and falls back to common semantic job-card markup. Fine-tune
# selectors per source here whenever a site's markup changes.
_CARD_SELECTOR = "article, [data-job-id], [data-testid*=job], [class*=job-card], [class*=job-item], [class*=job-listing]"
_TITLE_SELECTOR = "h2 a, h3 a, [class*=job-title] a, [class*=title] a, a[href*=job], a[href*=offre]"
HTML_TARGETS = [
    {"name": "Moovijob", "url": "https://www.moovijob.com/offres-emploi/jobs-luxembourg/domaine-informatique-dev/date-14-derniers-jours", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "ICTjob.lu", "url": "https://www.ictjob.lu/en/search-it-jobs?keywords=React%20OR%20%22React%20Native%22%20OR%20TypeScript%20OR%20Node.js%20OR%20Laravel&keywords_options=OR&locationItems=3422&skipParentLocationItems=1", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Jobs.lu", "url": "https://en.jobs.lu/Jobs.aspx?Categories=14&Keywords=React&Regions=1", "item_selector": "div.job-listing, tr, article", "title_selector": "h2 a, h3 a, a[href*=Jobs.aspx]", "link_selector": "h2 a, h3 a, a[href*=Jobs.aspx]"},
    {"name": "Work in Luxembourg", "url": "https://www.work-in-luxembourg.lu/en/jobs", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Welcome to the Jungle", "url": "https://www.welcometothejungle.com/fr/pages/emploi-developpeur-react-js?page=1", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Collective.work", "url": "https://www.collective.work/jobs/fr?query=React", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "ICTjobs.be", "url": "https://www.ictjobs.be/", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Jobs.ch", "url": "https://www.jobs.ch/en/vacancies/?term=React", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "DevITjobs.ch", "url": "https://swissdevjobs.ch/jobs/React/all", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Landing.jobs", "url": "https://landing.jobs/jobs?search=React", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Teamlyzer", "url": "https://pt.teamlyzer.com/companies/jobs?profession_role=fullstack", "item_selector": "article, [class*=job], [class*=vaga]", "title_selector": "h2 a, h3 a, [class*=title] a", "link_selector": "h2 a, h3 a, [class*=title] a"},
    {"name": "InfoJobs Espagne", "url": "https://www.infojobs.net/jobsearch/search-results/list.xhtml?keyword=react", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Tecnoempleo", "url": "https://www.tecnoempleo.com/ofertas-trabajo/?pagina=1&te=react", "item_selector": "article, .oferta, [class*=oferta], [class*=job]", "title_selector": "h2 a, h3 a, [class*=title] a", "link_selector": "h2 a, h3 a, [class*=title] a"},
    {"name": "DevITjobs.it", "url": "https://devitjobs.it/jobs?search=React", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Talent.com Italie", "url": "https://it.talent.com/jobs?k=react&l=Italia", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Guichet-Emplois Canada", "url": "https://www.jobbank.gc.ca/jobsearch/jobsearch?searchstring=software%20developer&locationstring=Canada", "item_selector": "article, [class*=result], [class*=job]", "title_selector": "h3 a, h2 a, a[href*=jobposting]", "link_selector": "h3 a, h2 a, a[href*=jobposting]"},
    {"name": "Jobillico", "url": "https://www.jobillico.com/en/job-offers?skwd=React", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "Talent.com Canada", "url": "https://ca.talent.com/jobs?k=react&l=Canada", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
    {"name": "EU Remote Jobs", "url": "https://euremotejobs.com/jobs/", "item_selector": "article, .job_listing, [class*=job-card], [class*=job-item]", "title_selector": "h2 a, h3 a, .position a", "link_selector": "h2 a, h3 a, .position a"},
    {"name": "Free-Work", "url": "https://www.free-work.com/fr/tech-it/jobs/informatique?page=0", "item_selector": "article, [class*=job-card], [class*=job-item], [data-testid*=job]", "title_selector": "h2 a, h3 a, [class*=title] a, a[href*='/jobs/']", "link_selector": "h2 a, h3 a, [class*=title] a, a[href*='/jobs/']", "max_pages": 2},
    {"name": "Upwork", "url": "https://www.upwork.com/nx/search/jobs/?q=react%20node.js%20laravel", "item_selector": _CARD_SELECTOR, "title_selector": _TITLE_SELECTOR, "link_selector": _TITLE_SELECTOR},
]
JOB_SOURCE_NOTES = {
    "Malt France": "Place de marché de profils/missions, contenus accessibles après connexion ; pas de flux public exploitable.",
    "Malt Belgique": "Place de marché de profils/missions, contenus accessibles après connexion ; pas de flux public exploitable.",
    "Upwork": "Recherche publique configurée ; peut limiter les résultats selon session, robots et anti-bot.",
    "Welcome to the Jungle": "Page de recherche publique configurée ; le site peut rendre les offres côté navigateur.",
    "Landing.jobs": "La recherche publique peut demander une session ; les résultats HTML dépendent du rendu du portail.",
    "DevITjobs.ch": "Le portail tech suisse correspondant est SwissDevJobs.ch ; recherche React publique configurée.",
    "InfoJobs Italie": "Portail officiellement fermé ; connecteur désactivé.",
    "EURES": "Portail officiel européen ; crée une recherche et une alerte natives (titres et descriptions ne sont pas toujours traduits).",
    "ADEM JobBoard": "Portail officiel des offres déclarées au Luxembourg ; connexion candidat nécessaire pour postuler.",
}
# Registry of requested portals. Most require source-specific selectors or an API;
# only entries mirrored by RSS/API/HTML_TARGETS are actively collected.
JOB_SITES = [
    {"name": "Moovijob", "url": "https://www.moovijob.com/offres-emploi/jobs-luxembourg/domaine-informatique-dev", "zone": "Luxembourg"},
    {"name": "ICTjob.lu", "url": "https://www.ictjob.lu/fr", "zone": "Luxembourg"},
    {"name": "Jobs.lu", "url": "https://www.jobs.lu/", "zone": "Luxembourg"},
    {"name": "Work in Luxembourg", "url": "https://www.work-in-luxembourg.lu/", "zone": "Luxembourg"},
    {"name": "Welcome to the Jungle", "url": "https://www.welcometothejungle.com/", "zone": "France / Europe"},
    {"name": "Collective.work", "url": "https://www.collective.work/jobs/fr", "zone": "France / Suisse"},
    {"name": "Malt France", "url": "https://www.malt.fr/", "zone": "France / freelance"},
    {"name": "Malt Belgique", "url": "https://www.malt.be/", "zone": "Belgique / freelance"},
    {"name": "ICTjobs.be", "url": "https://www.ictjobs.be/", "zone": "Belgique"},
    {"name": "Jobs.ch", "url": "https://www.jobs.ch/", "zone": "Suisse"},
    {"name": "DevITjobs.ch", "url": "https://swissdevjobs.ch/jobs/React/all", "zone": "Suisse"},
    {"name": "Landing.jobs", "url": "https://landing.jobs/", "zone": "Portugal / Europe"},
    {"name": "Teamlyzer", "url": "https://teamlyzer.com/jobs", "zone": "Portugal"},
    {"name": "InfoJobs Espagne", "url": "https://www.infojobs.net/", "zone": "Espagne"},
    {"name": "Tecnoempleo", "url": "https://www.tecnoempleo.com/", "zone": "Espagne"},
    {"name": "InfoJobs Italie", "url": "https://www.infojobs.it/", "zone": "Italie"},
    {"name": "DevITjobs.it", "url": "https://devitjobs.it/", "zone": "Italie"},
    {"name": "Talent.com Italie", "url": "https://it.talent.com/jobs?k=react&l=Italia", "zone": "Italie"},
    {"name": "EURES", "url": "https://eures.europa.eu/jobseekers_en", "zone": "Europe"},
    {"name": "ADEM JobBoard", "url": "https://adem.public.lu/fr/demandeurs-demploi/consulter-offres-demploi/adem-jobboard.html", "zone": "Luxembourg"},
    {"name": "Free-Work", "url": "https://www.free-work.com/fr/tech-it/jobs/informatique?page=0", "zone": "France / Freelance / IT"},
    {"name": "Guichet-Emplois Canada", "url": "https://www.guichetemplois.gc.ca/", "zone": "Canada"},
    {"name": "Jobillico", "url": "https://www.jobillico.com/", "zone": "Canada"},
    {"name": "Talent.com Canada", "url": "https://ca.talent.com/", "zone": "Canada"},
    {"name": "We Work Remotely", "url": "https://weworkremotely.com/", "zone": "Remote / worldwide"},
    {"name": "Remotive", "url": "https://remotive.com/", "zone": "Remote / worldwide"},
    {"name": "Jobicy", "url": "https://jobicy.com/", "zone": "Remote / worldwide"},
    {"name": "EU Remote Jobs", "url": "https://euremotejobs.com/", "zone": "Europe remote"},
    {"name": "Upwork", "url": "https://www.upwork.com/", "zone": "Freelance worldwide"},
]
_ATS_URLS = {
    "greenhouse": "https://boards.greenhouse.io/{company}",
    "lever": "https://jobs.lever.co/{company}",
    "ashby": "https://jobs.ashbyhq.com/{company}",
}
JOB_SITES += [{"name": board["name"], "url": _ATS_URLS[board["kind"].lower()].format(company=board["company"]), "zone": "International / IT"} for board in ATS_BOARDS]
JOB_SOURCE_NOTES.update({board["name"]: f"API publique {board['kind'].title()} limitée aux offres de cet employeur." for board in ATS_BOARDS})
# Recruiters and consulting firms are catalogued separately from active parsers:
# each career page needs a verified ATS endpoint or per-site selectors before it
# can be collected reliably. These links make the network useful immediately.
RECRUITMENT_AGENCIES = [
    {"name": "InTech", "url": "https://www.intech.lu/jobs/", "zone": "Luxembourg", "category": "Agence / ESN"},
    {"name": "Sword Group", "url": "https://www.sword-group.com/careers/", "zone": "Luxembourg / Europe", "category": "Agence / ESN"},
    {"name": "Seyos", "url": "https://www.seyos.fr/", "zone": "France / Luxembourg", "category": "Cabinet de recrutement"},
    {"name": "SII Luxembourg", "url": "https://www.groupe-sii.com/en/careers", "zone": "Luxembourg", "category": "Agence / ESN"},
    {"name": "Sopra Steria", "url": "https://careers.soprasteria.com/", "zone": "Europe", "category": "Agence / ESN"},
    {"name": "Capgemini", "url": "https://www.capgemini.com/careers/", "zone": "Europe / Canada", "category": "Agence / ESN"},
    {"name": "CTG", "url": "https://www.ctg.eu/careers", "zone": "Luxembourg / Europe", "category": "Agence / ESN"},
    {"name": "Alten", "url": "https://www.alten.com/careers/", "zone": "Europe / Canada", "category": "Agence / ESN"},
    {"name": "Akkodis", "url": "https://www.akkodis.com/en/careers", "zone": "Europe / Canada", "category": "Agence / ESN"},
    {"name": "Randstad Luxembourg", "url": "https://www.randstad.lu/jobs/", "zone": "Luxembourg", "category": "Cabinet de recrutement"},
    {"name": "Adecco Luxembourg", "url": "https://www.adecco.lu/", "zone": "Luxembourg", "category": "Cabinet de recrutement"},
    {"name": "Hays Luxembourg", "url": "https://www.hays.lu/", "zone": "Luxembourg", "category": "Cabinet de recrutement"},
    {"name": "Michael Page", "url": "https://www.michaelpage.com/jobs/technology", "zone": "International", "category": "Cabinet de recrutement"},
    {"name": "Robert Half", "url": "https://www.roberthalf.com/", "zone": "International / Canada", "category": "Cabinet de recrutement"},
    {"name": "Huxley", "url": "https://www.huxley.com/en/", "zone": "Europe / Canada", "category": "Cabinet IT"},
    {"name": "Computer Futures", "url": "https://www.computerfutures.com/", "zone": "Europe / Canada", "category": "Cabinet IT"},
    {"name": "Progressive", "url": "https://www.progressiverecruitment.com/", "zone": "Europe / Canada", "category": "Cabinet IT"},
    {"name": "Robert Walters", "url": "https://www.robertwalters.com/", "zone": "Europe / Canada", "category": "Cabinet de recrutement"},
    {"name": "Aubay", "url": "https://www.aubay.com/en/careers/", "zone": "Europe", "category": "Agence / ESN"},
    {"name": "Devoteam", "url": "https://careers.devoteam.com/", "zone": "Europe", "category": "Agence / ESN"},
    {"name": "Wavestone", "url": "https://www.wavestone.com/en/careers/", "zone": "Europe", "category": "Agence / Conseil"},
    {"name": "GFT", "url": "https://www.gft.com/int/en/careers", "zone": "Europe / Canada", "category": "Agence / ESN"},
    {"name": "Inetum", "url": "https://www.inetum.com/en/careers", "zone": "Europe", "category": "Agence / ESN"},
    {"name": "Accenture", "url": "https://www.accenture.com/careers", "zone": "International", "category": "Agence / Conseil"},
    {"name": "NTT DATA", "url": "https://www.nttdata.com/global/en/careers", "zone": "International", "category": "Agence / ESN"},
    {"name": "Deloitte Luxembourg", "url": "https://www.deloitte.com/lu/en/careers.html", "zone": "Luxembourg", "category": "Cabinet / Conseil IT"},
    {"name": "PwC Luxembourg", "url": "https://www.pwc.lu/en/careers.html", "zone": "Luxembourg", "category": "Cabinet / Conseil IT"},
    {"name": "EY Luxembourg", "url": "https://www.ey.com/en_lu/careers", "zone": "Luxembourg", "category": "Cabinet / Conseil IT"},
    {"name": "KPMG Luxembourg", "url": "https://kpmg.com/lu/en/home/careers.html", "zone": "Luxembourg", "category": "Cabinet / Conseil IT"},
    {"name": "Free-Work", "url": "https://www.free-work.com/", "zone": "France / Europe", "category": "Plateforme freelance"},
    {"name": "Collective.work", "url": "https://www.collective.work/jobs/fr", "zone": "France / Suisse", "category": "Plateforme freelance"},
    {"name": "Comet", "url": "https://www.comet.co/", "zone": "France / Europe", "category": "Plateforme freelance"},
    {"name": "LeHibou", "url": "https://www.lehibou.com/", "zone": "France", "category": "Plateforme freelance"},
    {"name": "Hays Canada", "url": "https://www.hays.ca/", "zone": "Canada", "category": "Cabinet de recrutement"},
    {"name": "TEKsystems", "url": "https://www.teksystems.com/en/careers", "zone": "Canada / Amérique du Nord", "category": "Cabinet IT"},
    {"name": "Kforce", "url": "https://www.kforce.com/find-work/", "zone": "Canada / Amérique du Nord", "category": "Cabinet IT"},
    {"name": "Motion Recruitment", "url": "https://motionrecruitment.com/", "zone": "Amérique du Nord", "category": "Cabinet IT"},
    {"name": "Randstad Canada", "url": "https://www.randstad.ca/jobs/", "zone": "Canada", "category": "Cabinet de recrutement"},
    {"name": "Robert Half Technology Canada", "url": "https://www.roberthalf.com/ca/en/jobs", "zone": "Canada", "category": "Cabinet IT"},
    {"name": "Malt", "url": "https://www.malt.com/", "zone": "Europe", "category": "Plateforme freelance"},
    {"name": "Jean-Michel.io", "url": "https://jean-michel.io/", "zone": "France", "category": "Plateforme freelance"},
    {"name": "Upwork", "url": "https://www.upwork.com/nx/search/jobs/", "zone": "International", "category": "Plateforme freelance"},
]
JOB_SITES.extend(RECRUITMENT_AGENCIES)
JOB_SOURCE_CATEGORIES = {item["name"]: item.get("category", "Portail d'emploi") for item in JOB_SITES}
JOB_SOURCE_CATEGORIES.update({"We Work Remotely": "Employeur direct", "Remotive": "Employeur direct", "Jobicy": "Employeur direct", "RemoteOK": "Employeur direct", "Arbeitnow": "Employeur direct", "LinkedIn": "LinkedIn"})
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
CANDIDATE_NAME = os.getenv("CANDIDATE_NAME", "")
CANDIDATE_EMAIL = os.getenv("CANDIDATE_EMAIL", "")
CANDIDATE_PHONE = os.getenv("CANDIDATE_PHONE", "")
CANDIDATE_LINKEDIN = os.getenv("CANDIDATE_LINKEDIN", "")
CANDIDATE_GITHUB = os.getenv("CANDIDATE_GITHUB", "")
CANDIDATE_WEBSITE = os.getenv("CANDIDATE_WEBSITE", "")
CANDIDATE_CV_PATH = os.getenv("CANDIDATE_CV_PATH", "")
MIN_PROFILE_MATCH = max(0, min(100, int(os.getenv("MIN_PROFILE_MATCH", "70"))))
REQUEST_TIMEOUT = 18
REQUEST_RETRIES = 3
REQUEST_DELAY_SECONDS = 1.2
MAX_PER_SOURCE = 150
CONTACT_LOOKUPS_PER_RUN = 20
CONTACT_LOOKUP_DELAY_SECONDS = 1.5
ADEM_TITLE_KEYWORDS = [
    "développeur", "developer", "software engineer", "full stack", "full-stack",
    "cybersecurity", "cybersécurité", "pentest", "pentester", "penetration test",
    "appsec", "security engineer", "security analyst", "analyste sécurité", "sécurité informatique",
    "administrateur sécurité", "vulnerability analyst",
]

# Optional LinkedIn guest search. Disabled by default: public guest endpoints can
# rate-limit automated clients. Local .eml alert ingestion and search links remain
# available without making network requests.
LINKEDIN_GUEST_ENABLED = os.getenv("LINKEDIN_GUEST_ENABLED", "false").lower() in {"1", "true", "yes"}
LINKEDIN_MAX_QUERIES = max(1, min(12, int(os.getenv("LINKEDIN_MAX_QUERIES", "4"))))
LINKEDIN_ALERTS_DIR = DATA_DIR / "linkedin_alerts"
LINKEDIN_SEARCH_TERMS = ["React Full Stack", "Next.js TypeScript", "Node.js Laravel", "AppSec Pentest"]
LINKEDIN_SEARCH_LOCATIONS = ["Luxembourg", "France", "Belgium", "Switzerland", "Canada", "Europe", "Worldwide"]
MAX_JOB_AGE_DAYS = max(0, int(os.getenv("MAX_JOB_AGE_DAYS", "30")))
EXCLUDE_STALE_JOBS = os.getenv("EXCLUDE_STALE_JOBS", "true").lower() in {"1", "true", "yes"}
REQUEST_JITTER_SECONDS = 0.6
HTTP_CACHE_TTL_SECONDS = max(0, int(os.getenv("HTTP_CACHE_TTL_SECONDS", "300")))
HTTP_CACHE_DIR = DATA_DIR / "http_cache"
