"""Low-impact LinkedIn helpers: search links and locally received alert emails.

Authenticated scraping is deliberately unsupported. Guest search is opt-in and
limited to a small number of first-page queries; HTTP 429/999 stops that source.
"""
from __future__ import annotations

from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from bs4 import BeautifulSoup

import config


def search_links() -> list[dict[str, str]]:
    """Return direct LinkedIn search links for configured skills and regions."""
    links: list[dict[str, str]] = []
    for term in config.LINKEDIN_SEARCH_TERMS:
        for location in config.LINKEDIN_SEARCH_LOCATIONS:
            query = urlencode({"keywords": term, "location": location, "f_TPR": "r604800"})
            links.append({"term": term, "location": location,
                          "url": f"https://www.linkedin.com/jobs/search/?{query}"})
    return links


def _message_text(message: Any) -> str:
    chunks: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() not in {"text/plain", "text/html"}:
                continue
            try:
                chunks.append(part.get_content())
            except (LookupError, UnicodeDecodeError):
                continue
    elif message.get_content_type() in {"text/plain", "text/html"}:
        try:
            chunks.append(message.get_content())
        except (LookupError, UnicodeDecodeError):
            pass
    return "\n".join(chunks)


def collect_alert_emails(directory: Path | None = None) -> list[dict[str, str]]:
    """Parse LinkedIn job-alert .eml files from a local, user-controlled folder."""
    folder = directory or config.LINKEDIN_ALERTS_DIR
    if not folder.is_dir():
        return []
    results: list[dict[str, str]] = []
    for path in sorted(folder.glob("*.eml")):
        try:
            message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
            body = _message_text(message)
            soup = BeautifulSoup(body, "html.parser")
            for anchor in soup.select('a[href*="linkedin.com/jobs/view/"]'):
                title = anchor.get_text(" ", strip=True)
                href = anchor.get("href", "").split("?", 1)[0]
                if title and href:
                    parent = anchor.find_parent(["tr", "div", "li"])
                    summary = parent.get_text(" ", strip=True) if parent else title
                    results.append({"title": title[:240], "link": href, "summary": summary[:7000],
                                    "source": "LinkedIn Job Alert (email)",
                                    "published": message.get("Date", "")})
        except (OSError, ValueError, TypeError):
            continue
    return results


def collect_guest_search() -> list[dict[str, str]]:
    """Fetch a tightly bounded set of public guest results; never uses session cookies."""
    if not config.LINKEDIN_GUEST_ENABLED:
        return []
    import logging
    import requests

    from .collectors import HEADERS, _throttle_host

    log = logging.getLogger(__name__)
    results: list[dict[str, str]] = []
    # LinkedIn does not publish a stable guest API contract. Use one page per
    # query and stop entirely on 429/999 rather than attempting to evade limits.
    queries = search_links()[:config.LINKEDIN_MAX_QUERIES]
    for query in queries:
        params = {"keywords": query["term"], "location": query["location"], "start": 0}
        try:
            _throttle_host("https://www.linkedin.com")
            response = requests.get(
                "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
                params=params, headers=HEADERS, timeout=config.REQUEST_TIMEOUT,
            )
            if response.status_code in {429, 999}:
                log.warning("LinkedIn guest search rate-limited (HTTP %s); stopping this source", response.status_code)
                break
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            for card in soup.select("li, .base-card"):
                title_node = card.select_one("h3, .base-search-card__title")
                link_node = card.select_one('a[href*="/jobs/view/"]')
                company_node = card.select_one("h4, .base-search-card__subtitle")
                location_node = card.select_one(".job-search-card__location")
                if not title_node or not link_node:
                    continue
                title = title_node.get_text(" ", strip=True)
                link = link_node.get("href", "").split("?", 1)[0]
                details = " ".join(node.get_text(" ", strip=True) for node in (company_node, location_node) if node)
                if title and link:
                    results.append({"title": title[:240], "link": link, "summary": f"{details} {query['location']} {query['term']}",
                                    "source": "LinkedIn (recherche publique)", "published": ""})
        except requests.RequestException as exc:
            log.info("LinkedIn guest query failed: %s", type(exc).__name__)
            continue
    return results
