import base64
import http.client
import json
import tempfile
import unittest
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from jobwatch import app, application_store, backup, web
from jobwatch.followups import calendar_export


@contextmanager
def dashboard():
    with ThreadingHTTPServer(("127.0.0.1", 0), web.Handler) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()


def request(port, method, target, *, headers=None, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        data = json.dumps(payload).encode() if payload is not None else None
        conn.request(method, target, body=data, headers=headers or {})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


class ApplicationSafetyTests(unittest.TestCase):
    def test_backup_restores_only_missing_records_and_keeps_pack_content(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            applications = root / "applications.json"
            folder = root / "packs" / "example-pack"
            folder.mkdir(parents=True)
            (folder / "pitch_et_lettre.md").write_text("Lettre modifiée à la main", encoding="utf-8")
            records = {"archived": {"status": "Favori", "title": "Ancienne candidature",
                                    "pack_directory": r"C:\old\packs\example-pack"},
                       "current": {"status": "Refus"}}
            archive = backup.encrypt(backup.portable_records(records, folder.parent), "phrase de test")
            self.assertNotIn(b"Ancienne", archive)
            with self.assertRaisesRegex(ValueError, "incorrecte"):
                backup.decrypt(archive, "mauvais secret")
            application_store.write(applications, {"current": {"status": "Entretien"}})
            with (
                patch.object(web, "APPLICATIONS", applications),
                patch.object(web, "PACKS", folder.parent),
                patch.object(web, "read_jobs", return_value=[]),
                dashboard() as port,
            ):
                headers = {"Origin": f"http://127.0.0.1:{port}"}
                data = {"password": "phrase de test", "archive": base64.b64encode(archive).decode()}
                status, preview = request(port, "POST", "/api/backup/preview", headers=headers, payload=data)
                self.assertEqual((status, json.loads(preview)), (200, {"total": 2, "new": 1, "kept": 1}))
                self.assertNotIn("archived", application_store.read(applications))
                status, _ = request(port, "POST", "/api/backup/restore", headers=headers, payload=data)
                self.assertEqual(status, 200)
                status, result = request(port, "POST", "/api/packs", headers=headers, payload={"job_id": "archived"})
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(result)["files"]["pitch_et_lettre.md"], "Lettre modifiée à la main")
                status, data = request(port, "POST", "/api/backup/export", headers=headers, payload={"password": "phrase de test"})
                self.assertEqual(status, 200)
                self.assertEqual(backup.decrypt(data, "phrase de test")["current"]["status"], "Entretien")
            self.assertFalse(Path(application_store.read(applications)["archived"]["pack_directory"]).is_absolute())

    def test_host_and_origin_checks_apply_to_network_requests(self):
        with dashboard() as port:
            self.assertEqual(request(port, "GET", "/")[0], 200)
            self.assertEqual(request(port, "GET", "/api/profile", headers={"Host": "untrusted.example"})[0], 403)
            self.assertEqual(request(port, "HEAD", "/", headers={"Host": "untrusted.example"})[0], 403)
            self.assertEqual(request(port, "POST", "/api/run", headers={"Origin": "http://untrusted.example"}, payload={})[0], 403)

    def test_reminder_confirmation_keeps_concurrent_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "applications.json"
            sent = {"status": "Candidature envoyée", "next_followup_date": "2026-11-24"}
            application_store.write(path, {
                "same": {**sent, "notes": "Modification dans le tableau de bord"},
                "rescheduled": {**sent, "next_followup_date": "2026-12-02"},
            })
            with patch.object(app, "APPLICATIONS", path):
                app._mark_reminders_sent([("same", sent), ("rescheduled", sent)])
            result = application_store.read(path)
            self.assertEqual(result["same"]["notes"], "Modification dans le tableau de bord")
            self.assertIn("last_followup_reminder_date", result["same"])
            self.assertNotIn("last_followup_reminder_date", result["rescheduled"])

    def test_calendar_keeps_utf8_and_escapes_titles(self):
        data = calendar_export({
            "a": {"status": "Candidature envoyée", "title": "é" * 45 + ",\nTest", "next_followup_date": "2026-12-12"},
            "b": {"status": "Refus", "next_followup_date": "2026-12-12"},
        })
        self.assertEqual(data.count(b"BEGIN:VEVENT"), 1)
        self.assertTrue(all(len(line) <= 75 for line in data.split(b"\r\n")))
        self.assertIn("é" * 45 + r"\,\nTest", data.replace(b"\r\n ", b"").decode())
        self.assertIn(b"DTSTART;VALUE=DATE:20261212", data)
