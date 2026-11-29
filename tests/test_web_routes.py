import io
import json
import tempfile
import unittest
import csv
from pathlib import Path
from unittest.mock import Mock, patch

from jobwatch.web import Handler
from jobwatch.prospecting import normalize_osm_element, upsert_prospects


class WebRouteTests(unittest.TestCase):
    def test_pack_route_generates_and_persists_prepared_status(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack_dir = root / "packs" / "example-job-id"
            pack_dir.mkdir(parents=True)
            files = {}
            for name in ("pitch_et_lettre.md", "resume_cv_highlights.md", "fiche_entretien.md"):
                path = pack_dir / name
                path.write_text("draft", encoding="utf-8")
                files[name] = str(path)
            app_path = root / "applications.json"
            app_path.write_text("{}", encoding="utf-8")
            job = {"id": "job-id", "title": "React Developer", "company": "Example", "link": "https://example.org/job", "type": "EMPLOI / CDI", "lieu_principal": "Luxembourg", "zones_detectees": "Luxembourg", "cv_match_skills": "react"}
            output = {}
            handler = Handler.__new__(Handler)
            handler.path = "/api/packs"
            handler.headers = {"Host": "localhost", "Origin": "http://localhost", "Content-Length": "21"}
            payload = json.dumps({"job_id": "job-id"}).encode()
            handler.headers["Content-Length"] = str(len(payload))
            handler.rfile = io.BytesIO(payload)
            handler.send_error = Mock()
            handler._json = lambda value, status=200: output.update(payload=value, status=status)
            result = {"directory": str(pack_dir), **files, "linkedin_recruiter_search": "https://linkedin.example/search", "career_site": "https://example.org/job"}
            with patch("jobwatch.web.APPLICATIONS", app_path), patch("jobwatch.web.PACKS", root / "packs"), patch("jobwatch.web.read_jobs", return_value=[job]), patch("jobwatch.web.prepare_pack", return_value=result):
                handler.do_POST()
                stored = json.loads(app_path.read_text(encoding="utf-8"))
        self.assertEqual(stored["job-id"]["status"], "Candidature préparée")
        self.assertTrue(stored["job-id"]["pack_directory"].endswith("example-job-id"))
        self.assertEqual(output["payload"]["files"]["pitch_et_lettre.md"], "draft")
        handler.wfile = io.BytesIO()

    def test_followup_draft_action_persists_on_application(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "applications.json"
            path.write_text(json.dumps({"job-1": {"status": "Candidature envoyée"}}), encoding="utf-8")
            body = json.dumps({"action": "save_followup_draft", "job_id": "job-1", "followup_draft": "Bonjour, je reviens vers vous."}).encode()
            handler = Handler.__new__(Handler)
            handler.path = "/api/applications"
            handler.headers = {"Host": "localhost", "Origin": "http://localhost", "Content-Length": str(len(body))}
            handler.rfile = io.BytesIO(body)
            handler.send_error = Mock()
            handler._json = Mock()
            with patch("jobwatch.web.APPLICATIONS", path):
                handler.do_POST()
                saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["job-1"]["followup_draft"], "Bonjour, je reviens vers vous.")

    def test_application_csv_export_includes_contact_and_is_excel_compatible(self):
        handler = Handler.__new__(Handler)
        handler.path = "/applications.csv"
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        apps = {"job-1": {"status": "Candidature envoyée", "next_followup_date": "2026-12-01", "recruiter_contact": {"email": "contact@example.org"}}}
        jobs = [{"id": "job-1", "title": "React Developer", "source": "Demo", "cv_match_percent": "90", "link": "https://example.org/job"}]
        with patch("jobwatch.web.read_applications", return_value=apps), patch("jobwatch.web.read_jobs", return_value=jobs):
            handler.do_GET()
        data = handler.wfile.getvalue()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=";"))
        self.assertEqual(rows[0]["recruiter_email"], "contact@example.org")
        self.assertEqual(rows[0]["title"], "React Developer")

    def test_prospect_api_returns_source_attribution_and_saved_leads(self):
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "prospects.sqlite3"
            record = normalize_osm_element({"type": "node", "id": 1, "lat": 49.6, "lon": 6.1,
                                            "tags": {"name": "Demo Cabinet", "office": "lawyer", "addr:city": "Luxembourg"}}, "LU")
            upsert_prospects([record], database)
            handler = Handler.__new__(Handler)
            handler.path = "/api/prospects"
            output = {}
            handler._json = lambda value, status=200: output.update(payload=value, status=status)
            with patch("jobwatch.prospecting.DB_PATH", database):
                handler.do_GET()
        self.assertEqual(output["payload"]["prospects"][0]["name"], "Demo Cabinet")
        self.assertEqual(output["payload"]["attribution"], "© OpenStreetMap contributors")

    def test_prospect_action_route_persists_qualified_status(self):
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "prospects.sqlite3"
            record = normalize_osm_element({"type": "node", "id": 2, "lat": 49.6, "lon": 6.1,
                                            "tags": {"name": "Demo Shop", "shop": "clothes", "addr:city": "Luxembourg"}}, "LU")
            upsert_prospects([record], database)
            body = json.dumps({"prospect_id": record["id"], "status": "qualified"}).encode()
            handler = Handler.__new__(Handler)
            handler.path = "/api/prospects/action"
            handler.headers = {"Host": "localhost", "Origin": "http://localhost", "Content-Length": str(len(body))}
            handler.rfile = io.BytesIO(body)
            handler.send_error = Mock()
            handler._json = Mock()
            with patch("jobwatch.prospecting.DB_PATH", database):
                handler.do_POST()
            self.assertTrue(handler._json.called)
            from jobwatch.prospecting import read_prospects
            self.assertEqual(read_prospects(database)[0]["status"], "qualified")


if __name__ == "__main__":
    unittest.main()
