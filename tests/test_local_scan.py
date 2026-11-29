import argparse
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from jobwatch import app


class LocalScanTests(unittest.TestCase):
    def test_scan_without_telegram_writes_reports_and_preserves_pending_queue(self):
        raw_job = {
            "title": "Développeur Full-Stack React / Node.js",
            "summary": "CDI Luxembourg, développement full stack React TypeScript Node.js",
            "link": "https://example.org/jobs/fullstack",
            "source": "Test",
            "published": datetime.now().isoformat(),
        }
        args = argparse.Namespace(dry_run=False, test_telegram=False, quiet=True, cleanup_days=None)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pending = root / "pending_notifications.json"
            original_queue = json.dumps([{
                "message": "Exécution précédente",
                "pdf": str(root / "ancien.pdf"),
                "csv": str(root / "ancien.csv"),
            }])
            pending.write_text(original_queue, encoding="utf-8")
            with (
                patch.multiple(app, SEEN=root / "seen_jobs.json", MASTER=root / "opportunites_master.csv",
                               REPORTS=root / "rapports", PENDING=pending, APPLICATIONS=root / "applications.json"),
                patch.multiple(app.config, STATE_DIR=root, TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="",
                               CONTACT_LOOKUPS_PER_RUN=0, MIN_PROFILE_MATCH=70),
                patch.object(app, "collect_all", return_value=[raw_job]),
                patch.object(app, "send_report") as send_report,
                patch("builtins.print"),
            ):
                self.assertEqual(app.run(args), 0)

            send_report.assert_not_called()
            self.assertEqual(pending.read_text(encoding="utf-8"), original_queue)
            self.assertTrue((root / "opportunites_master.csv").is_file())
            self.assertTrue((root / "seen_jobs.json").is_file())
            self.assertEqual({path.suffix for path in (root / "rapports").iterdir()}, {".csv", ".pdf"})
