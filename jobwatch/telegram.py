"""Telegram delivery with bounded retries and explicit response validation."""
from __future__ import annotations

import logging
from pathlib import Path
import time

import requests

import config

LOG = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def _post(method: str, *, data: dict, files: dict | None = None) -> bool:
    if not is_configured():
        LOG.warning("Telegram non configuré : renseigner TELEGRAM_BOT_TOKEN et TELEGRAM_CHAT_ID dans .env")
        return False
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}"
    for attempt in range(3):
        if files:
            for item in files.values():
                if isinstance(item, tuple) and len(item) > 1 and hasattr(item[1], "seek"):
                    item[1].seek(0)
        try:
            response = requests.post(url, data=data, files=files, timeout=25)
            response.raise_for_status()
            result = response.json()
            if result.get("ok"):
                return True
            LOG.error("Telegram a refusé %s : %s", method, result.get("description", "réponse API invalide"))
            return False
        except (requests.RequestException, ValueError) as exc:
            # Requests may embed the complete bot-token URL in exception text.
            detail = str(exc).replace(config.TELEGRAM_BOT_TOKEN, "[TOKEN MASQUÉ]") if config.TELEGRAM_BOT_TOKEN else str(exc)
            if attempt < 2:
                LOG.warning("Telegram indisponible pour %s (tentative %s/3): %s", method, attempt + 1, detail)
                time.sleep(2 ** attempt)
            else:
                LOG.error("Échec Telegram (%s) après 3 tentatives: %s", method, detail)
    return False


def send_report(message: str, pdf_path: Path, csv_path: Path) -> bool:
    if not _post("sendMessage", data={"chat_id": config.TELEGRAM_CHAT_ID, "text": message, "disable_web_page_preview": "true"}):
        return False
    sent = True
    for path in (pdf_path, csv_path):
        try:
            with path.open("rb") as stream:
                sent = _post("sendDocument", data={"chat_id": config.TELEGRAM_CHAT_ID, "caption": path.name}, files={"document": (path.name, stream)}) and sent
        except OSError as exc:
            LOG.error("Pièce jointe inaccessible %s: %s", path, exc)
            sent = False
    return sent


def send_message(message: str) -> bool:
    """Send a text-only operational digest, such as due follow-up reminders."""
    return _post("sendMessage", data={"chat_id": config.TELEGRAM_CHAT_ID, "text": message, "disable_web_page_preview": "true"})
