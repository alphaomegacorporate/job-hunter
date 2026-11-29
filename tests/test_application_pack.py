import tempfile
import unittest
from pathlib import Path

from jobwatch.application_pack import build_pack, prepare_pack
from jobwatch.normalize import normalize_job
from datetime import datetime, timezone


class ApplicationPackTests(unittest.TestCase):
    def test_luxembourg_pack_mentions_adem_and_contains_all_documents(self):
        job = {"id": "ab12cd34", "title": "Full-Stack React Developer", "company": "Example Tech", "type": "EMPLOI / CDI", "lieu_principal": "Luxembourg", "zones_detectees": "Luxembourg", "adem": True, "cv_match_skills": "react, typescript", "link": "https://example.org/jobs/1"}
        pack = build_pack(job)
        self.assertIn("procédure accélérée ADEM", pack["pitch_et_lettre.md"])
        self.assertIn("react", pack["resume_cv_highlights.md"])
        self.assertIn("ADEM", pack["fiche_entretien.md"])
        with tempfile.TemporaryDirectory() as temporary:
            output = prepare_pack(job, Path(temporary))
            self.assertTrue(Path(output["pitch_et_lettre.md"]).is_file())
            self.assertTrue(Path(output["fiche_entretien.md"]).is_file())

    def test_recent_qualified_or_priority_job_is_fast_track(self):
        raw = {"title": "Full-Stack React Developer", "summary": "React, TypeScript, full-time, Luxembourg", "source": "Test", "published": datetime.now(timezone.utc).isoformat(), "link": "https://example.org/role"}
        job = normalize_job(raw)
        self.assertTrue(job["fast_track"])
        self.assertEqual(job["freshness_tag"], "Moins de 48 h")


if __name__ == "__main__":
    unittest.main()
