"""Company prospect discovery from public OpenStreetMap business listings.

Missing OSM website tags are treated as "not listed", never as proof that a
company has no website. This module stores company facts only; it deliberately
does not harvest personal email addresses or send outreach to companies.
"""
from __future__ import annotations

import json
import logging
import random
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote_plus

import requests

import config

LOG = logging.getLogger(__name__)
DB_PATH = config.DATA_DIR / "prospecting.sqlite3"
OSM_SOURCE = "OpenStreetMap contributors"
OSM_ATTRIBUTION = "© OpenStreetMap contributors — https://www.openstreetmap.org/copyright"
USER_AGENT = "JobHunterProspects/1.0 (local business research; respectful, low-volume requests)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS prospects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  country TEXT NOT NULL,
  country_code TEXT NOT NULL,
  city TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  website TEXT NOT NULL DEFAULT '',
  website_status TEXT NOT NULL DEFAULT 'non_renseigne',
  website_checked_at TEXT NOT NULL DEFAULT '',
  latitude REAL,
  longitude REAL,
  source TEXT NOT NULL,
  source_url TEXT NOT NULL,
  source_updated_at TEXT NOT NULL DEFAULT '',
  evidence_json TEXT NOT NULL DEFAULT '[]',
  details_json TEXT NOT NULL DEFAULT '{}',
  potential_score INTEGER NOT NULL DEFAULT 0,
  score_reasons TEXT NOT NULL DEFAULT '',
  recommended_offer TEXT NOT NULL DEFAULT '',
  outreach_draft TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'new',
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  telegram_sent_at TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS prospects_rank_idx ON prospects(status, telegram_sent_at, potential_score DESC);
CREATE TABLE IF NOT EXISTS prospect_scans (
  country_code TEXT NOT NULL,
  scanned_at TEXT NOT NULL,
  records_seen INTEGER NOT NULL,
  prospects_upserted INTEGER NOT NULL,
  error TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(country_code, scanned_at)
);
CREATE TABLE IF NOT EXISTS prospect_digests (
  digest_date TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  prospect_ids TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT NOT NULL DEFAULT ''
);
"""

COUNTRIES = {
    "LU": "Luxembourg", "BE": "Belgique", "FR": "France", "DE": "Allemagne",
    "CH": "Suisse", "CA": "Canada", "PT": "Portugal", "ES": "Espagne",
    "IT": "Italie", "NL": "Pays-Bas", "GB": "Royaume-Uni", "IE": "Irlande",
    "US": "États-Unis", "AU": "Australie",
}
SERVICE_FIT = {
    "restaurant": (18, "Site vitrine avec menu et demande de réservation"),
    "cafe": (15, "Site vitrine avec horaires, menu et itinéraire"),
    "fast_food": (14, "Site mobile avec menu et commande ou réservation"),
    "hotel": (20, "Site multilingue avec présentation et réservation"),
    "guest_house": (18, "Site vitrine multilingue avec demandes de réservation"),
    "shop": (17, "Catalogue en ligne ou boutique e-commerce"),
    "beauty": (17, "Site vitrine avec galerie et prise de rendez-vous"),
    "hairdresser": (16, "Site vitrine avec services et prise de rendez-vous"),
    "clinic": (18, "Site professionnel avec informations et prise de contact"),
    "doctors": (18, "Site professionnel avec présentation et informations pratiques"),
    "dentist": (18, "Site professionnel avec services et demande de rendez-vous"),
    "lawyer": (19, "Site professionnel multilingue avec prise de contact"),
    "accountant": (18, "Site professionnel avec services et formulaire de contact"),
    "company": (14, "Site vitrine professionnel avec portfolio et formulaire de contact"),
    "consulting": (18, "Site vitrine avec études de cas et prise de rendez-vous"),
    "estate_agent": (18, "Site catalogue avec fiches de biens et formulaire de contact"),
    "school": (16, "Site institutionnel multilingue avec admissions et actualités"),
}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    columns = {row[1] for row in db.execute("PRAGMA table_info(prospects)")}
    if "details_json" not in columns:
        db.execute("ALTER TABLE prospects ADD COLUMN details_json TEXT NOT NULL DEFAULT '{}' ")
    return db


def build_overpass_query(country_code: str) -> str:
    code = country_code.upper().strip()
    if code not in COUNTRIES:
        raise ValueError(f"Pays non configuré : {code}")
    return f'''[out:json][timeout:90];
area["ISO3166-1"="{code}"]["admin_level"="2"]->.target;
(
  nwr(area.target)["name"]["shop"];
  nwr(area.target)["name"]["office"];
  nwr(area.target)["name"]["craft"];
  nwr(area.target)["name"]["amenity"~"restaurant|cafe|fast_food|clinic|doctors|dentist|school"];
  nwr(area.target)["name"]["tourism"~"hotel|guest_house"];
  nwr(area.target)["name"]["healthcare"~"clinic|doctor|dentist"];
  nwr(area.target)["name"]["office"="estate_agent"];
);
out center tags;'''


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _element_category(tags: dict[str, str]) -> str:
    for key in ("shop", "office", "craft", "amenity", "tourism", "healthcare"):
        if tags.get(key):
            return f"{key}:{tags[key]}"
    return "entreprise"


def _element_address(tags: dict[str, str]) -> tuple[str, str]:
    bits = [tags.get(key, "") for key in ("addr:housenumber", "addr:street", "addr:postcode", "addr:city")]
    return _clean(" ".join(bit for bit in bits if bit)), _clean(tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village"))


DETAIL_TAGS = {
    "opening_hours": "Horaires", "cuisine": "Cuisine", "capacity": "Capacité",
    "rooms": "Chambres", "brand": "Marque", "operator": "Enseigne / opérateur",
    "reservation": "Réservation", "booking": "Réservation en ligne",
    "wheelchair": "Accessibilité", "takeaway": "À emporter", "delivery": "Livraison",
    "outdoor_seating": "Terrasse", "internet_access": "Accès internet", "levels": "Étages",
    "building": "Type de bâtiment", "building:levels": "Niveaux du bâtiment",
}


def public_business_details(tags: dict[str, Any]) -> dict[str, str]:
    """Keep useful establishment attributes while excluding contact/personal fields."""
    return {label: _clean(tags.get(key))[:300] for key, label in DETAIL_TAGS.items() if _clean(tags.get(key))}


def score_prospect(record: dict[str, Any]) -> tuple[int, list[str], str]:
    """Return an explainable commercial-priority score, not a payment probability."""
    reasons: list[str] = []
    score = 0
    website_status = record.get("website_status", "non_renseigne")
    if website_status == "non_renseigne":
        score += 30
        reasons.append("Aucun site n’est référencé dans la fiche source (à vérifier)")
    elif website_status == "inaccessible":
        score += 25
        reasons.append("Le site référencé n’a pas répondu au contrôle léger")
    elif website_status == "site_actif":
        reasons.append("Un site actif est référencé; piste de refonte seulement si un défaut est confirmé")

    country_code = str(record.get("country_code", "")).upper()
    if country_code == "LU":
        score += 20
        reasons.append("Zone prioritaire : Luxembourg")
    elif country_code in {"BE", "FR", "DE"}:
        score += 12
        reasons.append("Zone proche : Grande Région")
    elif country_code in {"CH", "NL", "PT", "ES", "IT", "IE", "GB"}:
        score += 8
        reasons.append("Zone européenne ciblée")
    else:
        score += 3
        reasons.append("Zone internationale")

    category = str(record.get("category", "")).casefold()
    category_key = category.split(":", 1)[-1]
    fit, offer = SERVICE_FIT.get(category_key, (8, "Site vitrine professionnel avec formulaire de contact"))
    score += fit
    reasons.append(f"Besoin web plausible pour le secteur ({category_key})")

    tags = record.get("tags", {}) if isinstance(record.get("tags"), dict) else {}
    digital_signals = []
    if tags.get("opening_hours"):
        digital_signals.append("horaires publiés")
    if tags.get("brand") or tags.get("operator"):
        score += 6
        digital_signals.append("marque ou opérateur déclaré")
    if tags.get("capacity") or tags.get("rooms"):
        score += 4
        digital_signals.append("capacité d’accueil indiquée")
    if tags.get("reservation") or tags.get("booking"):
        score += 5
        digital_signals.append("réservation déjà pertinente")
    if digital_signals:
        reasons.append("Signal d’activité : " + ", ".join(digital_signals))

    if record.get("city"):
        score += 4
        reasons.append("Localisation renseignée")
    if record.get("source_url"):
        score += 5
        reasons.append("Fiche source vérifiable")
    return min(100, score), reasons, offer


def normalize_osm_element(element: dict[str, Any], country_code: str) -> dict[str, Any] | None:
    tags = element.get("tags") or {}
    name = _clean(tags.get("name") or tags.get("brand"))
    if not name or element.get("type") not in {"node", "way", "relation"} or not element.get("id"):
        return None
    website = _clean(tags.get("website") or tags.get("contact:website"))
    if website and not re.match(r"^https?://", website, re.I):
        website = "https://" + website
    address, city = _element_address(tags)
    center = element.get("center") or element
    osm_type, osm_id = str(element["type"]), str(element["id"])
    record: dict[str, Any] = {
        "id": f"osm:{osm_type}:{osm_id}", "name": name, "country": COUNTRIES[country_code.upper()],
        "country_code": country_code.upper(), "city": city, "address": address,
        "category": _element_category(tags), "website": website,
        "website_status": "non_renseigne" if not website else "à_vérifier",
        "latitude": center.get("lat"), "longitude": center.get("lon"),
        "source": OSM_SOURCE, "source_url": f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
        "source_updated_at": str(element.get("timestamp", "")), "tags": tags,
        "business_details": public_business_details(tags),
    }
    score, reasons, offer = score_prospect(record)
    record.update({"potential_score": score, "score_reasons": reasons, "recommended_offer": offer})
    record["search_url"] = "https://www.google.com/search?q=" + quote_plus(f'{name} {city} {record["country"]} website')
    record["outreach_draft"] = (
        f"Bonjour,\n\nJe suis développeur web indépendant et j’aide les entreprises à présenter clairement leurs services en ligne. "
        f"En recherchant des entreprises du secteur {record['category'].split(':')[-1]}, j’ai vu que votre fiche OpenStreetMap ne référence pas de site web. "
        "Il est possible que vous en ayez déjà un; je préfère donc vérifier avant de vous proposer quoi que ce soit. "
        f"Si vous souhaitez améliorer votre présence en ligne, je peux vous présenter une piste adaptée : {offer.lower()}.\n\n"
        "Cordialement,\n[Votre nom]"
    )
    return record


def parse_overpass(payload: dict[str, Any], country_code: str, limit: int = 3000) -> list[dict[str, Any]]:
    if payload.get("remark"):
        raise ValueError(_clean(payload["remark"])[:300])
    elements = payload.get("elements", [])
    if not isinstance(elements, list):
        raise ValueError("Réponse Overpass sans liste d’éléments")
    records = []
    for item in elements:
        if isinstance(item, dict):
            record = normalize_osm_element(item, country_code)
            if record:
                records.append(record)
        if len(records) >= limit:
            break
    return records


def collect_country(country_code: str, *, endpoint: str | None = None, timeout: int = 120) -> list[dict[str, Any]]:
    url = endpoint or config.PROSPECT_OVERPASS_URL
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = requests.post(url, data={"data": build_overpass_query(country_code)},
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=(10, timeout))
            response.raise_for_status()
            return parse_overpass(response.json(), country_code, config.PROSPECT_SCAN_LIMIT)
        except requests.RequestException as exc:
            last_error = exc
            if attempt < 2:
                time.sleep((2 ** attempt) + random.uniform(0.15, 0.8))
    raise RuntimeError(f"Overpass indisponible après 3 tentatives : {last_error}") from last_error


def verify_websites(records: list[dict[str, Any]], *, limit: int | None = None) -> None:
    """Check only a small capped number of known root URLs; never crawl site pages."""
    checks = 0
    cap = config.PROSPECT_WEBSITE_CHECK_LIMIT if limit is None else max(0, limit)
    seen_domains: set[str] = set()
    for record in records:
        url = record.get("website", "")
        if not url or checks >= cap:
            continue
        domain = re.sub(r"^https?://", "", url, flags=re.I).split("/", 1)[0].casefold()
        if domain in seen_domains:
            continue
        seen_domains.add(domain)
        try:
            response = requests.head(url, headers={"User-Agent": USER_AGENT}, timeout=(4, 6), allow_redirects=True)
            if response.status_code in {405, 501}:
                response.close()
                response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(4, 6), allow_redirects=True, stream=True)
            status = "site_actif" if response.status_code < 400 else "inaccessible"
            response.close()
        except requests.RequestException:
            status = "inaccessible"
        checked_at = now_iso()
        checks += 1
        for item in records:
            if item.get("website") and re.sub(r"^https?://", "", item["website"], flags=re.I).split("/", 1)[0].casefold() == domain:
                item["website_status"] = status
                item["website_checked_at"] = checked_at
                score, reasons, offer = score_prospect(item)
                item.update(potential_score=score, score_reasons=reasons, recommended_offer=offer)
        time.sleep(0.8)


def upsert_prospects(records: list[dict[str, Any]], path: Path = DB_PATH) -> int:
    if not records:
        return 0
    timestamp = now_iso()
    with closing(connect(path)) as db, db:
        for item in records:
            # Do not persist contact email/phone tags, which may identify a natural person.
            evidence = list(item.get("score_reasons", [])) + [f"Source : {item.get('source_url', '')}"]
            db.execute("""INSERT INTO prospects
                (id,name,country,country_code,city,address,category,website,website_status,website_checked_at,
                 latitude,longitude,source,source_url,source_updated_at,evidence_json,details_json,potential_score,score_reasons,
                 recommended_offer,outreach_draft,first_seen_at,last_seen_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,country=excluded.country,country_code=excluded.country_code,
                  city=excluded.city,address=excluded.address,category=excluded.category,website=excluded.website,
                  website_status=excluded.website_status,
                  website_checked_at=CASE WHEN excluded.website_checked_at='' THEN prospects.website_checked_at ELSE excluded.website_checked_at END,
                  latitude=excluded.latitude,longitude=excluded.longitude,source=excluded.source,source_url=excluded.source_url,
                  source_updated_at=excluded.source_updated_at,evidence_json=excluded.evidence_json,details_json=excluded.details_json,
                  potential_score=excluded.potential_score,score_reasons=excluded.score_reasons,
                  recommended_offer=excluded.recommended_offer,outreach_draft=excluded.outreach_draft,last_seen_at=excluded.last_seen_at""",
                (item["id"], item["name"], item["country"], item["country_code"], item.get("city", ""), item.get("address", ""),
                 item.get("category", ""), item.get("website", ""), item.get("website_status", "non_renseigne"), item.get("website_checked_at", ""),
                 item.get("latitude"), item.get("longitude"), item["source"], item["source_url"], item.get("source_updated_at", ""),
                 json.dumps(evidence, ensure_ascii=False), json.dumps(item.get("business_details", {}), ensure_ascii=False),
                 item["potential_score"], " · ".join(item["score_reasons"]),
                 item["recommended_offer"], item["outreach_draft"], timestamp, timestamp))
    return len(records)


def record_scan(country_code: str, records_seen: int, upserted: int, error: str = "", path: Path = DB_PATH) -> None:
    with closing(connect(path)) as db, db:
        db.execute("INSERT OR REPLACE INTO prospect_scans VALUES (?,?,?,?,?)",
                   (country_code.upper(), now_iso(), records_seen, upserted, error[:500]))


def scan_country(country_code: str, *, path: Path = DB_PATH, collector: Callable[..., list[dict[str, Any]]] = collect_country) -> int:
    code = country_code.upper().strip()
    records = collector(code)
    verify_websites(records)
    count = upsert_prospects(records, path)
    record_scan(code, len(records), count, path=path)
    LOG.info("Prospection %s : %d fiches récupérées, %d prospects actualisés", code, len(records), count)
    return count


def read_prospects(path: Path = DB_PATH, *, limit: int = 1000, country_code: str = "", status: str = "") -> list[dict[str, Any]]:
    query = "SELECT * FROM prospects WHERE 1=1"
    params: list[Any] = []
    if country_code:
        query += " AND country_code=?"; params.append(country_code.upper())
    if status:
        query += " AND status=?"; params.append(status)
    query += " ORDER BY potential_score DESC, last_seen_at DESC LIMIT ?"; params.append(limit)
    with closing(connect(path)) as db, db:
        rows = [dict(row) for row in db.execute(query, params)]
    for row in rows:
        row["evidence"] = json.loads(row.pop("evidence_json", "[]") or "[]")
        row["business_details"] = json.loads(row.pop("details_json", "{}") or "{}")
        row["score_reasons"] = [part.strip() for part in row.get("score_reasons", "").split("·") if part.strip()]
        row["search_url"] = "https://www.google.com/search?q=" + quote_plus(f"{row['name']} {row['city']} {row['country']} website")
    return rows


def update_prospect(prospect_id: str, *, status: str | None = None, notes: str | None = None, path: Path = DB_PATH) -> bool:
    allowed = {"new", "qualified", "contacted", "client", "not_relevant", "do_not_contact"}
    if status is not None and status not in allowed:
        raise ValueError("Statut prospect invalide")
    updates, values = [], []
    if status is not None:
        updates.append("status=?"); values.append(status)
    if notes is not None:
        updates.append("notes=?"); values.append(notes[:4000])
    if not updates:
        return False
    values.append(prospect_id)
    with closing(connect(path)) as db, db:
        cursor = db.execute(f"UPDATE prospects SET {', '.join(updates)} WHERE id=?", values)
    return cursor.rowcount > 0


def prospect_stats(path: Path = DB_PATH) -> dict[str, Any]:
    with closing(connect(path)) as db, db:
        total = db.execute("SELECT COUNT(*) FROM prospects").fetchone()[0]
        missing = db.execute("SELECT COUNT(*) FROM prospects WHERE website_status='non_renseigne'").fetchone()[0]
        eligible = db.execute("SELECT COUNT(*) FROM prospects WHERE status IN ('new','qualified') AND telegram_sent_at='' AND potential_score>=? AND website_status IN ('non_renseigne','inaccessible')", (config.PROSPECT_MIN_SCORE,)).fetchone()[0]
        latest_row = db.execute("SELECT country_code,scanned_at,records_seen,prospects_upserted,error FROM prospect_scans ORDER BY scanned_at DESC LIMIT 1").fetchone()
        latest = latest_row[1] if latest_row else ""
        today = datetime.now().date().isoformat()
        digest = db.execute("SELECT status,prospect_ids FROM prospect_digests WHERE digest_date=?", (today,)).fetchone()
    return {"total": total, "website_not_listed": missing, "eligible_for_digest": eligible,
            "last_scan": latest, "daily_digest_status": digest[0] if digest else "pending",
            "sent_today": len(json.loads(digest[1])) if digest and digest[0] == "sent" else 0,
            "last_scan_country": latest_row[0] if latest_row else "",
            "last_scan_records": latest_row[2] if latest_row else 0,
            "last_scan_upserted": latest_row[3] if latest_row else 0,
            "last_scan_error": latest_row[4] if latest_row else ""}


def _digest_message(rows: list[dict[str, Any]], digest_date: str) -> str:
    def compact(value: Any, maximum: int = 150) -> str:
        value = _clean(value)
        return value if len(value) <= maximum else value[: maximum - 1].rstrip() + "…"

    lines = [f"🎯 Prospects web du jour · {digest_date}",
             f"Sélection : {len(rows)} / 5 · score de potentiel commercial (heuristique, pas une probabilité de paiement)", ""]
    for index, row in enumerate(rows, 1):
        site = "Aucun site référencé (à vérifier)" if row["website_status"] == "non_renseigne" else f"Site à vérifier : {compact(row['website'] or row['website_status'], 100)}"
        reasons = compact("; ".join(row["score_reasons"][:3]), 180)
        lines.extend([
            f"{index}. {compact(row['name'], 90)} — {compact(row['city'] or row['country'], 60)} · {row['potential_score']}/100",
            f"Secteur : {compact(row['category'], 70)} | {site}",
            f"Piste : {compact(row['recommended_offer'], 130)}",
            f"Pourquoi : {reasons}",
            f"Source (© OpenStreetMap contributors) : {row['source_url']} | Vérifier : {row['search_url']}",
            "Brouillon : « Bonjour, je suis développeur web indépendant… »",
            "",
        ])
    lines.append("Les fiches signalent les sites absents de la source, pas une absence confirmée. Vérifie chaque entreprise avant de la contacter.")
    message = "\n".join(lines)
    if len(message) > 4090:
        # URLs are normally short, but a defensive cap protects Telegram's message limit.
        message = message[:4080].rsplit("\n\n", 1)[0]
        message += "\n\nDétails et brouillons : consulte la vue Prospects web."
    return message


def send_daily_digest(*, path: Path = DB_PATH, sender: Callable[[str], bool] | None = None, dry_run: bool = False, max_items: int | None = None) -> tuple[bool, str]:
    """Send one idempotent Telegram digest per local calendar day, with at most five prospects."""
    cap = min(5, max(0, config.PROSPECT_DAILY_MAX if max_items is None else max_items))
    if cap == 0:
        return False, "Quota quotidien à zéro; aucun prospect sélectionné."
    if dry_run and not path.exists():
        return False, "Aucune base de prospects : le mode dry-run n’a rien créé."
    digest_date = datetime.now().date().isoformat()
    if dry_run:
        db_context = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        db_context.row_factory = sqlite3.Row
    else:
        db_context = connect(path)
    with closing(db_context) as db, db:
        old = db.execute("SELECT status FROM prospect_digests WHERE digest_date=?", (digest_date,)).fetchone()
        if old:
            return False, f"Digest déjà réservé aujourd’hui (état : {old['status']}); aucune nouvelle fiche envoyée."
        rows = [dict(row) for row in db.execute("""SELECT * FROM prospects
            WHERE status IN ('new','qualified') AND telegram_sent_at='' AND potential_score>=?
            AND website_status IN ('non_renseigne','inaccessible')
            ORDER BY potential_score DESC, last_seen_at DESC LIMIT ?""",
            (config.PROSPECT_MIN_SCORE, cap))]
        for row in rows:
            row["score_reasons"] = [part.strip() for part in row.get("score_reasons", "").split("·") if part.strip()]
            row["search_url"] = "https://www.google.com/search?q=" + quote_plus(f"{row['name']} {row['city']} {row['country']} website")
        if not rows:
            return False, "Aucun prospect ne dépasse le seuil de qualité aujourd’hui."
        message = _digest_message(rows, digest_date)
        if dry_run:
            return False, message
        ids = [row["id"] for row in rows]
        db.execute("INSERT INTO prospect_digests(digest_date,status,prospect_ids,message,created_at) VALUES(?,?,?,?,?)",
                   (digest_date, "reserved", json.dumps(ids), message, now_iso()))
    if sender is None:
        from .telegram import send_message
        sender = send_message
    try:
        ok = sender(message)
    except Exception:
        LOG.exception("Résultat d’envoi Telegram incertain pour le digest de prospects")
        ok = False
    with closing(connect(path)) as db, db:
        if ok:
            db.execute("UPDATE prospect_digests SET status='sent',sent_at=? WHERE digest_date=?", (now_iso(), digest_date))
            db.executemany("UPDATE prospects SET telegram_sent_at=?,status=CASE WHEN status='new' THEN 'qualified' ELSE status END WHERE id=?",
                           [(now_iso(), ident) for ident in ids])
        else:
            # Do not auto-repeat a possibly delivered message; the daily cap is strict.
            db.execute("UPDATE prospect_digests SET status='delivery_unknown' WHERE digest_date=?", (digest_date,))
    return ok, f"Digest Telegram {'envoyé' if ok else 'non confirmé'} : {len(rows)} prospect(s)."
