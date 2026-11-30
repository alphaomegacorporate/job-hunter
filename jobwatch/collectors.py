"""Fault-tolerant adapters for RSS, public JSON APIs, and configured HTML pages."""
from __future__ import annotations

import json
import base64
import hashlib
import logging
import random
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup

import config

LOG = logging.getLogger(__name__)
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 JobHunter/2.1"}
_HOST_LOCK = Lock()
_HOST_NEXT: dict[str, float] = {}
CACHE_WRITES_ALLOWED = True


def _throttle_host(url: str) -> None:
    host = url.split("/", 3)[2].lower() if "://" in url else url
    with _HOST_LOCK:
        now = time.monotonic()
        wait = max(0.0, _HOST_NEXT.get(host, now) - now)
        _HOST_NEXT[host] = now + wait + max(0.8, config.REQUEST_DELAY_SECONDS)
    if wait:
        time.sleep(wait)


def _cache_path(url: str):
    return config.HTTP_CACHE_DIR / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".json")


def _cached_response(url: str) -> requests.Response | None:
    if config.HTTP_CACHE_TTL_SECONDS <= 0:
        return None
    path = _cache_path(url)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - float(record["saved_at"]) > config.HTTP_CACHE_TTL_SECONDS:
            return None
        response = requests.Response()
        response.status_code = int(record["status"])
        response.url = url
        response.headers.update(record.get("headers", {}))
        response._content = base64.b64decode(record["body"])
        response._content_consumed = True
        response.encoding = record.get("encoding")
        return response
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _save_cached_response(url: str, response: requests.Response) -> None:
    if not CACHE_WRITES_ALLOWED or config.HTTP_CACHE_TTL_SECONDS <= 0 or response.status_code != 200:
        return
    path = _cache_path(url)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"saved_at": time.time(), "status": response.status_code,
                  "headers": {k: v for k, v in response.headers.items() if k.lower() in {"content-type", "content-encoding"}},
                  "encoding": response.encoding, "body": base64.b64encode(response.content).decode("ascii")}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        LOG.debug("HTTP cache write skipped: %s", type(exc).__name__)


def _source_result(name: str, status: str, count: int = 0, *, error: Exception | None = None) -> None:
    # Stable marker consumed by the dashboard; detail strings stay in the normal log.
    cause = getattr(error, "__cause__", None) or error
    response = getattr(cause, "response", None)
    if response is not None:
        reason = f"HTTP {response.status_code}"
    elif isinstance(cause, requests.Timeout):
        reason = "Délai de réponse dépassé"
    elif isinstance(cause, requests.ConnectionError):
        reason = "Connexion impossible"
    elif error:
        reason = type(cause).__name__
    else:
        reason = "Source indisponible" if status == "ERROR" else None
    LOG.info("SOURCE_RESULT|%s|%s|%d", name.replace("|", " "), status, count,
             extra={"source_result": (name, status, count, reason)})


def _compact_error(exc: Exception) -> str:
    detail = " ".join(str(exc).split())
    return f"{type(exc).__name__}: {detail[:180]}"


def _rss_name(url: str) -> str:
    host = url.split("/", 3)[2].lower() if "://" in url else url
    if "weworkremotely" in host: return "We Work Remotely"
    if "remotive" in host: return "Remotive"
    if "jobicy" in host: return "Jobicy"
    return host


def request(url: str) -> requests.Response:
    cached = _cached_response(url)
    if cached:
        return cached
    last_error: Exception | None = None
    for attempt in range(config.REQUEST_RETRIES):
        try:
            _throttle_host(url)
            response = requests.get(url, headers=HEADERS, timeout=config.REQUEST_TIMEOUT)
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After", "")
                try: delay = min(30.0, max(0.0, float(retry_after)))
                except ValueError: delay = min(2 ** attempt, 8) + random.uniform(0, config.REQUEST_JITTER_SECONDS)
                if attempt + 1 < config.REQUEST_RETRIES:
                    time.sleep(delay)
                    continue
            response.raise_for_status()
            _save_cached_response(url, response)
            return response
        except requests.RequestException as exc:
            last_error = exc
            if attempt + 1 < config.REQUEST_RETRIES:
                time.sleep(min(2 ** attempt, 8) + random.uniform(0, config.REQUEST_JITTER_SECONDS))
    raise RuntimeError(f"request failed after retries: {last_error}") from last_error


def _entry(title: str, link: str, summary: str = "", source: str = "", published: str = "", company: str = "") -> dict[str, str]:
    return {"title": title.strip(), "link": link.strip(), "summary": summary.strip(), "source": source, "published": published, "company": company}


def collect_rss(feeds: list[str] | None = None) -> list[dict[str, str]]:
    found = []
    for url in feeds if feeds is not None else config.RSS_FEEDS:
        try:
            response = request(url)
            feed = feedparser.parse(response.content)
            source = feed.feed.get("title", url)
            before = len(found)
            for item in feed.entries[:config.MAX_PER_SOURCE]:
                title = BeautifulSoup(item.get("title", ""), "html.parser").get_text(" ", strip=True)
                summary = BeautifulSoup(item.get("summary", item.get("description", "")), "html.parser").get_text(" ", strip=True)
                if title and item.get("link"):
                    found.append(_entry(title, item["link"], summary, source, item.get("published", "")))
            _source_result(_rss_name(url), "OK", len(found) - before)
        except Exception as exc:
            LOG.warning("RSS source failed (%s): %s", _rss_name(url), _compact_error(exc))
            _source_result(_rss_name(url), "ERROR", error=exc)
        time.sleep(config.REQUEST_DELAY_SECONDS)
    return found


def collect_apis(sources: list[dict[str, str]] | None = None) -> list[dict[str, str]]:
    found = []
    for source in sources if sources is not None else config.API_SOURCES:
        try:
            payload = request(source["url"]).json()
            kind = source.get("kind")
            if kind == "remoteok":
                records = payload[1:] if isinstance(payload, list) else []  # first element is API metadata
            elif kind == "arbeitnow":
                records = payload.get("data", [])
            else:
                records = payload if isinstance(payload, list) else payload.get("data", [])
            before = len(found)
            for item in records[:config.MAX_PER_SOURCE]:
                title = item.get("position") or item.get("title", "")
                link = item.get("url") or item.get("job_url") or item.get("link", "")
                summary = item.get("description") or item.get("tags") or ""
                if isinstance(summary, list):
                    summary = " ".join(map(str, summary))
                loc = item.get("location") or item.get("candidate_required_location") or ""
                summary = f"{summary} {loc} {item.get('contract_type', '')}"
                if title and link:
                    company = str(item.get("company") or item.get("company_name") or item.get("employer_name") or "")
                    found.append(_entry(str(title), str(link), str(summary), source["name"], str(item.get("date", item.get("publication_date", ""))), company))
            _source_result(source["name"], "OK", len(found) - before)
        except Exception as exc:
            LOG.warning("API source failed (%s): %s", source.get("name", "API"), _compact_error(exc))
            _source_result(source.get("name", "API"), "ERROR", error=exc)
    return found


def _ats_board_url(board: dict[str, str]) -> str:
    company = board["company"]
    kind = board["kind"].lower()
    if kind == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true"
    if kind == "lever":
        return f"https://api.lever.co/v0/postings/{company}?mode=json&limit=100&skip=0"
    if kind == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{company}?includeCompensation=true"
    if kind == "smartrecruiters":
        return f"https://api.smartrecruiters.com/v1/companies/{company}/postings?limit={config.MAX_PER_SOURCE}"
    if kind == "breezy":
        return f"https://{company}.breezy.hr/json"
    if kind == "recruitee":
        return f"https://{company}.recruitee.com/api/offers/"
    if kind == "teamtailor":
        return f"https://{company}.teamtailor.com/jobs.json"
    raise ValueError(f"ATS inconnu: {kind}")


def _ats_location(item: dict[str, Any], kind: str) -> str:
    if kind in {"greenhouse", "smartrecruiters"}:
        location = item.get("location") or {}
        if isinstance(location, dict):
            return location.get("name", ", ".join(str(value) for value in location.values() if isinstance(value, str)))
        return str(location)
    if kind == "lever":
        categories = item.get("categories") or {}
        return str(categories.get("location", ""))
    locations = [item.get("location", "")]
    locations.extend(x.get("location", "") for x in (item.get("secondaryLocations") or []) if isinstance(x, dict))
    return ", ".join(str(value) for value in locations if value)


def _collect_ats_board(board: dict[str, str]) -> list[dict[str, str]]:
    name, kind = board["name"], board["kind"].lower()
    if kind in {"breezy", "recruitee", "teamtailor"}:
        payload = request(_ats_board_url(board)).json()
        records = payload if isinstance(payload, list) else payload.get("jobs", payload.get("offers", payload.get("data", [])))
        if not isinstance(records, list):
            raise ValueError("réponse ATS sans liste d'offres")
        found = []
        for item in records[:config.MAX_PER_SOURCE]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("name") or item.get("title") or "")
            description = item.get("description") or item.get("description_plain") or item.get("descriptionHtml") or item.get("body") or ""
            if isinstance(description, dict):
                description = " ".join(str(v) for v in description.values())
            location = item.get("location") or item.get("location_name") or item.get("city") or ""
            if isinstance(location, dict):
                location = location.get("name") or ", ".join(str(v) for v in location.values() if isinstance(v, str))
            url = (item.get("url") or item.get("apply_url") or item.get("applyUrl") or item.get("careers_url") or item.get("hostedUrl") or item.get("absolute_url") or "")
            if not url and item.get("slug"):
                url = f"https://{board['company']}.{ 'teamtailor.com' if kind == 'teamtailor' else 'recruitee.com' }/jobs/{item['slug']}"
            published = item.get("published_at") or item.get("publishedAt") or item.get("created_at") or item.get("createdAt") or ""
            if title and url:
                summary = BeautifulSoup(str(description), "html.parser").get_text(" ", strip=True)
                found.append(_entry(title, str(url), f"{summary} {location}"[:12000], name, str(published), board.get("company_name", board["company"])))
        return found
    if kind == "lever":
        records = []
        while len(records) < config.MAX_PER_SOURCE:
            skip = len(records)
            page_url = _ats_board_url(board).replace("skip=0", f"skip={skip}")
            page = request(page_url).json()
            if not isinstance(page, list): raise ValueError("réponse Lever invalide")
            records.extend(page[:config.MAX_PER_SOURCE - len(records)])
            if len(page) < 100 or not page: break
            time.sleep(config.REQUEST_DELAY_SECONDS)
    else:
        payload = request(_ats_board_url(board)).json()
        if isinstance(payload, dict):
            records = payload.get("jobs", []) if kind != "smartrecruiters" else payload.get("content", [])
        else: records = payload
    if not isinstance(records, list):
        raise ValueError("réponse ATS sans liste d'offres")
    found = []
    for item in records[:config.MAX_PER_SOURCE]:
        if not isinstance(item, dict): continue
        if kind == "greenhouse":
            title, link = item.get("title", ""), item.get("absolute_url", "")
            description = item.get("content", "")
            department = ", ".join(d.get("name", "") for d in (item.get("departments") or []) if isinstance(d, dict))
            extra = department
            published = item.get("updated_at", "")
        elif kind == "smartrecruiters":
            title = item.get("name", "")
            identifier = item.get("id", "")
            link = item.get("applyUrl") or (f"https://jobs.smartrecruiters.com/{board['company']}/{identifier}" if identifier else "")
            description = item.get("jobAd", {}).get("sections", {})
            if isinstance(description, dict):
                description = " ".join(str(section.get("text", "")) for section in description.values() if isinstance(section, dict))
            extra = str(item.get("typeOfEmployment", {}).get("label", ""))
            published = item.get("releasedDate", "")
        elif kind == "lever":
            title, link = item.get("text", ""), item.get("hostedUrl", "")
            description = item.get("descriptionPlain", item.get("description", ""))
            categories = item.get("categories") or {}
            extra = " ".join(str(categories.get(k, "")) for k in ("commitment", "team", "department"))
            published = item.get("createdAt", "")
        else:
            title, link = item.get("title", ""), item.get("jobUrl", "")
            description = item.get("descriptionPlain", item.get("descriptionHtml", ""))
            extra = " ".join(str(item.get(k, "")) for k in ("employmentType", "department", "team", "isRemote", "compensation"))
            published = item.get("publishedAt", "")
        if isinstance(published, (int, float)) or str(published).isdigit():
            timestamp = float(published)
            if timestamp > 10_000_000_000: timestamp /= 1000
            published = datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(timespec="seconds")
        description = BeautifulSoup(str(description), "html.parser").get_text(" ", strip=True)
        summary = " ".join(x for x in (description, _ats_location(item, kind), extra) if x)
        if title and link:
            found.append(_entry(str(title), str(link), summary[:12000], name, str(published), board["name"].split(" (", 1)[0]))
    return found


def collect_ats(boards: list[dict[str, str]] | None = None, *, dry_run: bool = False) -> list[dict[str, str]]:
    """Collect configured public employer boards, reporting each board independently."""
    found: list[dict[str, str]] = []
    if boards is None:
        from .source_catalog import active_boards
        selected_boards = active_boards(dry_run=dry_run)
    else:
        selected_boards = boards
    if not selected_boards: return found
    aggregate = len(selected_boards) > 25
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=min(config.ATS_WORKERS, len(selected_boards)), thread_name_prefix="ats-board") as pool:
        futures = {pool.submit(_collect_ats_board, board): board for board in selected_boards}
        for future in as_completed(futures):
            board = futures[future]
            try:
                jobs = future.result()
                found.extend(jobs)
                if not aggregate:
                    _source_result(board["name"], "OK", len(jobs))
            except Exception as exc:
                label = board.get("name", "ATS")
                if aggregate:
                    failures.append(label)
                    LOG.debug("ATS board failed (%s): %s", label, _compact_error(exc))
                else:
                    LOG.warning("ATS board failed (%s): %s", label, _compact_error(exc))
                    _source_result(label, "ERROR", error=exc)
    if aggregate:
        success = len(selected_boards) - len(failures)
        LOG.info("Collecte ATS globale : %d/%d boards répondent, %d offres brutes, %d échecs%s",
                 success, len(selected_boards), len(found), len(failures),
                 f" (exemples: {', '.join(failures[:8])})" if failures else "")
        _source_result("ATS Catalog", "OK" if success else "ERROR", len(found))
    return found


def collect_html(targets: list[dict[str, Any]] | None = None) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    selected_targets = targets if targets is not None else config.HTML_TARGETS
    if not selected_targets: return found
    # Parallelize only across distinct configured source pages to keep one failure isolated.
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="job-source") as pool:
        futures = {pool.submit(_collect_html_target, target): target for target in selected_targets}
        for future in as_completed(futures):
            target = futures[future]
            try:
                found.extend(future.result())
            except Exception as exc:
                LOG.warning("HTML source failed (%s): %s", target.get("name", "HTML"), _compact_error(exc))
                _source_result(target.get("name", "HTML"), "ERROR", error=exc)
    return found


def _jsonld_jobposting(soup: BeautifulSoup, base_url: str, source: str) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    def visit(value: Any) -> None:
        if isinstance(value, list):
            for child in value: visit(child)
        elif isinstance(value, dict):
            kind = value.get("@type", [])
            kinds = [kind] if isinstance(kind, str) else kind
            if any("JobPosting" in str(k) for k in kinds):
                title = str(value.get("title", ""))
                url = value.get("url") or value.get("mainEntityOfPage", "")
                if isinstance(url, dict): url = url.get("@id", "")
                description = BeautifulSoup(str(value.get("description", "")), "html.parser").get_text(" ", strip=True)
                location = value.get("jobLocation", "")
                if not isinstance(location, str): location = json.dumps(location, ensure_ascii=False)
                organization = value.get("hiringOrganization", {})
                if isinstance(organization, dict): organization = organization.get("name", source)
                employment = value.get("employmentType", "")
                if isinstance(employment, list): employment = " ".join(map(str, employment))
                summary = " ".join(x for x in (description, location, str(employment), str(value.get("jobLocationType", ""))) if x)
                if title and url:
                    records.append(_entry(title, urljoin(base_url, str(url)), summary, str(organization), str(value.get("datePosted", "")), str(organization)))
            if "@graph" in value: visit(value["@graph"])
    for node in soup.select('script[type="application/ld+json"]'):
        try: visit(json.loads(node.string or node.get_text()))
        except (json.JSONDecodeError, TypeError): continue
    return records


def _collect_html_target(target: dict[str, Any]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    url = target["url"]
    max_pages = max(1, min(int(target.get("max_pages", 1)), 3))
    visited: set[str] = set()
    for _ in range(max_pages):
        if url in visited: break
        visited.add(url)
        response = request(url)
        soup = BeautifulSoup(response.text, "html.parser")
        structured = _jsonld_jobposting(soup, url, target["name"])
        if structured:
            found.extend(structured[:config.MAX_PER_SOURCE])
        else:
            cards = []
            for selector in (target.get("item_selector", ""), 'article, [data-job-id], [data-testid*=job], [class*=job-card], [class*=job-item], [class*=job-listing]'):
                if selector:
                    try: cards = soup.select(selector)
                    except Exception: cards = []
                if cards: break
            for card in cards[:config.MAX_PER_SOURCE]:
                try:
                    title_node = card.select_one(target.get("title_selector", "a"))
                    link_node = card.select_one(target.get("link_selector", "a"))
                except Exception:
                    title_node = link_node = None
                if title_node is None and card.name == "a": title_node = card
                if link_node is None and title_node is not None and title_node.name == "a": link_node = title_node
                if not title_node or not link_node or not link_node.get("href"): continue
                title = title_node.get_text(" ", strip=True)
                if not title or len(title) > 240: continue
                summary_selector = target.get("summary_selector", "")
                try: summary_node = card.select_one(summary_selector) if summary_selector else None
                except Exception: summary_node = None
                summary = summary_node.get_text(" ", strip=True) if summary_node else card.get_text(" ", strip=True)
                found.append(_entry(title, urljoin(url, link_node["href"]), summary[:7000], target["name"], "", target.get("company", "")))
            # Fallback for listings whose cards use unrecognized, but semantic, markup.
            if not cards and not structured:
                for link in soup.select('a[href]'):
                    href, title = link.get("href", ""), link.get_text(" ", strip=True)
                    if not title or len(title) > 180 or not re.search(r"/(job|jobs|offre|offres|emploi|vacancy|vacancies|position)/", href, re.I): continue
                    parent = link.find_parent(["article", "li", "div"])
                    summary = parent.get_text(" ", strip=True) if parent else title
                    found.append(_entry(title, urljoin(url, href), summary[:7000], target["name"], ""))
        if len(found) >= config.MAX_PER_SOURCE: break
        next_selector = target.get("next_selector", "a[rel=next]")
        next_link = soup.select_one(next_selector) if next_selector else None
        if not next_link or not next_link.get("href"): break
        url = urljoin(url, next_link["href"])
        time.sleep(config.REQUEST_DELAY_SECONDS)
    LOG.info("Source HTML %s : %s fiches brutes", target["name"], len(found))
    _source_result(target["name"], "OK", len(found))
    return found[:config.MAX_PER_SOURCE]


def collect_all(source_filter: str | None = None, *, allow_cache_write: bool = True) -> list[dict[str, str]]:
    global CACHE_WRITES_ALLOWED
    CACHE_WRITES_ALLOWED = allow_cache_write
    from .linkedin import collect_alert_emails, collect_guest_search

    local_alerts = collect_alert_emails() if not source_filter or "linkedin" in source_filter.casefold() else []
    # Some managed execution environments deny socket creation entirely. Detect
    # that separately from a real resolver outage to avoid 27 misleading retries.
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.close()
    except PermissionError as exc:
        LOG.error("NETWORK_BLOCKED|Sortie réseau interdite par l’environnement d’exécution (%s).", type(exc).__name__)
        return local_alerts

    if not source_filter:
        return collect_rss() + collect_apis() + collect_ats(dry_run=not allow_cache_write) + collect_html() + local_alerts + collect_guest_search()
    wanted = source_filter.casefold()
    found: list[dict[str, str]] = []
    from .source_catalog import active_boards
    all_ats_boards = active_boards(dry_run=not allow_cache_write)
    if source_filter and source_filter.casefold() in {"luxembourg", "lux", "adem"}:
        all_ats_boards = [board for board in all_ats_boards if board.get("priority_zone") == "Luxembourg"]
    for collection, records in (("rss", config.RSS_FEEDS), ("api", config.API_SOURCES), ("ats", all_ats_boards), ("html", config.HTML_TARGETS)):
        if collection == "rss":
            urls = [url for url in records if wanted in _rss_name(url).casefold()]
            if urls:
                found.extend(collect_rss(urls))
        elif collection == "api":
            sources = [item for item in records if wanted in item["name"].casefold()]
            if sources:
                found.extend(collect_apis(sources))
        elif collection == "ats":
            boards = [item for item in records if wanted in item["name"].casefold() or (wanted in {"luxembourg", "lux", "adem"} and item.get("priority_zone") == "Luxembourg")]
            if boards:
                found.extend(collect_ats(boards))
        else:
            lux_html_sources = {"moovijob", "ictjob.lu", "jobs.lu", "work in luxembourg"}
            targets = [item for item in records if wanted in item["name"].casefold() or (wanted in {"luxembourg", "lux", "adem"} and item["name"].casefold() in lux_html_sources)]
            if targets:
                found.extend(collect_html(targets))
    if wanted in {"linkedin", "linkedin alert", "linkedin job alert"}:
        found.extend(local_alerts)
        found.extend(collect_guest_search())
    if not found:
        LOG.warning("Aucune source configurée ne correspond à --source %r", source_filter)
    return found


def lookup_public_contact(url: str) -> list[str]:
    """Extract public application emails from a specific job detail page."""
    try:
        response = request(url)
        soup = BeautifulSoup(response.text, "html.parser")
        candidates = [a.get("href", "")[7:] for a in soup.select('a[href^="mailto:"]')]
        candidates.extend(re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", soup.get_text(" ", strip=True), re.I))
        return sorted({email.split("?", 1)[0].strip(" .,;:") for email in candidates if "@" in email})
    except Exception as exc:
        LOG.info("Pas d'email public lisible sur la fiche (%s): %s", url, exc)
        return []
