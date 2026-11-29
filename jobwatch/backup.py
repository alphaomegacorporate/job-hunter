"""Portable application snapshots and non-destructive restoration."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from . import application_store
from .application_pack import PACK_DOCUMENTS, resolve_pack_directory

MAGIC = b"JobHunter Backup 1\n"
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_DOCUMENT = 256 * 1024


def portable_records(records: dict, packs: Path | None = None) -> dict:
    portable = {}
    for ident, original in records.items():
        if not isinstance(original, dict):
            raise ValueError("Enregistrement de candidature invalide.")
        record = dict(original)
        reference = record.pop("pack_directory", None)
        record.pop("pack_files", None)
        saved = record.get("pack_drafts")
        drafts = {}
        if isinstance(saved, dict):
            for name in PACK_DOCUMENTS:
                content = saved.get(name)
                if isinstance(content, str):
                    if len(content.encode("utf-8")) > MAX_DOCUMENT:
                        raise ValueError("Un document du dossier est trop volumineux.")
                    drafts[name] = content
        if packs is not None:
            folder = resolve_pack_directory(reference, packs)
            if folder:
                for name in PACK_DOCUMENTS:
                    path = folder / name
                    if path.is_file() and not path.is_symlink():
                        if path.stat().st_size > MAX_DOCUMENT:
                            raise ValueError("Un document du dossier est trop volumineux.")
                        drafts[name] = path.read_text(encoding="utf-8")
        if drafts:
            record["pack_drafts"] = drafts
        else:
            record.pop("pack_drafts", None)
        portable[ident] = record
    return portable


def _key(password: str, salt: bytes) -> Fernet:
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        raise ValueError("La phrase secrète doit contenir de 8 à 256 caractères.")
    kdf = Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=2**16)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8"))))


def encrypt(records: dict, password: str) -> bytes:
    data = json.dumps(records, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(data) > MAX_ARCHIVE * 3 // 4 - 256:
        raise ValueError("La sauvegarde dépasse la taille maximale.")
    salt = os.urandom(16)
    return MAGIC + salt + _key(password, salt).encrypt(data)


def decrypt(archive: bytes, password: str) -> dict:
    if not archive.startswith(MAGIC) or len(archive) > MAX_ARCHIVE or len(archive) <= len(MAGIC) + 16:
        raise ValueError("Format de sauvegarde invalide.")
    split = len(MAGIC) + 16
    try:
        data = _key(password, archive[len(MAGIC):split]).decrypt(archive[split:])
    except InvalidToken as exc:
        raise ValueError("Phrase secrète incorrecte ou sauvegarde endommagée.") from exc
    records = json.loads(data)
    if not isinstance(records, dict):
        raise ValueError("Contenu de sauvegarde invalide.")
    return portable_records(records)


def merge(path: Path, records: dict, *, apply: bool = False) -> dict:
    with application_store.lock(path):
        current = application_store.read(path, strict=True)
        new = {ident: record for ident, record in records.items() if ident not in current}
        if apply and new:
            application_store.write(path, {**current, **new})
        return {"total": len(records), "new": len(new), "kept": len(records) - len(new)}
