from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from jobwatch.source_history import read, save


class SourceHistoryTests(TestCase):
    def test_recent_outcomes_survive_restart_and_out_of_order_scans(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "source.sqlite3"
            save({"Demo": ("Demo", "ERROR", 0, "2026-11-30T14:00:00+00:00", "HTTP 503")}, path)
            save({"Demo": ("Demo", "OK", 7, "2026-11-30T13:00:00+00:00", None)}, path)
            status = read(path)["Demo"]
            self.assertEqual(status["status"], "ERROR")
            self.assertEqual(status["success_at"], "2026-11-30T13:00:00+00:00")

            save({"Demo": ("Demo", "OK", 3, "2026-11-30T15:00:00+00:00", None)}, path)
            status = read(path)["Demo"]
            self.assertEqual(status["status"], "OK")
            self.assertEqual(status["count"], 3)
            self.assertEqual(status["failure_reason"], "HTTP 503")
