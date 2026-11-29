import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jobwatch import app


class MasterMigrationTests(unittest.TestCase):
    def test_old_master_schema_is_extended_and_rows_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            master = Path(directory) / "opportunites_master.csv"
            with master.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["id", "record_origin", "title"], delimiter=";")
                writer.writeheader()
                writer.writerow({"id": "old-id", "record_origin": "LIVE", "title": "Old matching title"})
            new_job = {
                "id": "new-id", "type": "EMPLOI / CDI", "score": 8,
                "cv_match_percent": 82, "cv_match_reasons": "React + Node",
                "cv_match_skills": "react, node.js",
                "score_details": "Stack +4", "lieu_principal": "Remote",
                "zones_detectees": "Remote", "adem_label": "", "title": "React Developer",
                "source": "Test ATS", "published": "", "link": "https://example.org/1",
                "contact_emails": "", "email_subject": "Apply", "email_draft": "Draft",
            }
            with patch.object(app, "MASTER", master):
                app.append_master([new_job])
            with master.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream, delimiter=";")
                rows = list(reader)
                self.assertIn("cv_match_percent", reader.fieldnames)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["record_origin"], "LIVE")
            self.assertEqual(rows[0]["title"], "Old matching title")
            self.assertEqual(rows[1]["cv_match_percent"], "82")


if __name__ == "__main__":
    unittest.main()
