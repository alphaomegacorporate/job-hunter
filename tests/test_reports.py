import csv
import tempfile
import unittest
from pathlib import Path

from jobwatch.reports import summary_message, write_csv, write_pdf


class ReportTests(unittest.TestCase):
    def test_csv_is_excel_friendly_and_includes_match_signals(self):
        jobs = [{"title": "Développeur React", "type": "FREELANCE", "cv_match_percent": 88, "source_category": "Plateforme freelance", "relocation_signals": "remote"}]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.csv"
            write_csv(jobs, path)
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            with path.open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream, delimiter=";"))
        self.assertEqual(row["cv_match_percent"], "88")
        self.assertEqual(row["relocation_signals"], "remote")

    def test_pdf_and_telegram_summary_include_top_ranked_offers(self):
        jobs = [{"title": "React Full-Stack Developer", "type": "FREELANCE", "lieu_principal": "Luxembourg", "zones_detectees": "Luxembourg, Remote", "score": 12, "cv_match_percent": 91, "adem_label": "Eligible ADEM (Metier en penurie)", "source_category": "Agence / ESN", "link": "https://example.org/job"}]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.pdf"
            write_pdf(jobs, path)
            self.assertTrue(path.read_bytes().startswith(b"%PDF-1.4"))
        summary = summary_message(jobs)
        self.assertIn("Top opportunités", summary)
        self.assertIn("CV 91%", summary)
        self.assertIn("Luxembourg/ADEM: 1", summary)

    def test_fast_track_precedes_due_followups_in_digest(self):
        job = {"title": "React Engineer", "type": "EMPLOI / CDI", "lieu_principal": "Luxembourg", "score": 8, "cv_match_percent": 85, "fast_track": True, "fast_track_label": "FAST-TRACK (< 24h)", "source_category": "Employeur direct", "link": "https://example.org/new"}
        followups = [("id-1", {"title": "Ancienne candidature", "next_followup_date": "2026-11-24", "link": "https://example.org/old"})]
        summary = summary_message([job], followups)
        self.assertLess(summary.index("FAST-TRACK"), summary.index("RELANCES À FAIRE"))


if __name__ == "__main__":
    unittest.main()
