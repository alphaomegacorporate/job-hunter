from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from jobwatch import conferences


class ConferenceTests(unittest.TestCase):
    def test_rank_prioritizes_cameroon_then_remote_then_africa_with_french_first(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "conferences.sqlite3"
            rows = [
                ("Paris", "international", "onsite", "fr"),
                ("Kigali", "africa", "onsite", "en"),
                ("Bouaké", "africa", "hybrid", "fr,en"),
                ("Remote", "", "remote", "en"),
                ("Yaoundé", "cameroon", "onsite", ""),
                ("Lomé", "africa", "onsite", "fr,en"),
            ]
            conferences.save([
                conferences.Call(f"https://example.org/{index}", name, "speaker", "Test",
                                 region=region, attendance=attendance, languages=languages)
                for index, (name, region, attendance, languages) in enumerate(rows)
            ], path)
            self.assertEqual([row["title"] for row in conferences.list_calls(path, 2027)],
                             ["Yaoundé", "Bouaké", "Remote", "Lomé", "Kigali", "Paris"])

    def test_legacy_conference_database_migrates_without_losing_status(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "conferences.sqlite3"
            db = sqlite3.connect(path)
            with db:
                db.executescript("""
                    CREATE TABLE conference_calls (url TEXT, kind TEXT, title TEXT, source TEXT,
                        deadline TEXT, event_date TEXT, location TEXT, topic TEXT, status TEXT,
                        notified_deadline TEXT, PRIMARY KEY (kind, url));
                    INSERT INTO conference_calls VALUES ('https://example.org/', 'speaker', 'Local',
                        'Confs.tech', '', '', '', '', 'saved', '');
                """)
            db.close()
            row, = conferences.list_calls(path, 2027)
            self.assertEqual((row["status"], row["attendance"], row["languages"]), ("saved", "", ""))

    def test_catalog_uses_event_year_and_explicit_deadline(self):
        base = {"name": "Web Summit Demo", "startDate": "2027-04-01",
                "cfpUrl": "https://example.org/apply?edition=2027&utm_campaign=test",
                "cfpEndDate": "2026-12-19", "city": "Douala", "country": "Cameroon"}
        rows = conferences.catalog_calls([base, {**base, "startDate": "2026-04-01"},
                                         {**base, "cfpUrl": "javascript:alert(1)"}], "javascript", 2027)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].deadline, "2026-12-19")
        self.assertEqual(rows[0].url, "https://example.org/apply?edition=2027")

    def test_rss_publication_date_does_not_become_deadline(self):
        feed = b"""<rss version="2.0"><channel><title>Pitch</title><item>
        <title>Apply to pitch</title>
        <link>https://www.google.com/url?url=https%3A%2F%2Fexample.org%2Fpitch</link>
        <pubDate>Sat, 19 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>"""
        rows = conferences.feed_calls(feed, "pitch")
        self.assertEqual(rows, [conferences.Call("https://example.org/pitch", "Apply to pitch", "pitch", "RSS / Atom")])

    def test_scan_preserves_status_and_manual_deadline(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "conferences.sqlite3"
            url = "https://example.org/apply"
            conferences.save([conferences.Call(url, "Demo", "speaker", "Confs.tech",
                                               "2026-12-01", "2027-02-01", topic="javascript")], path)
            self.assertTrue(conferences.set_status(path, "speaker", url, "saved"))
            conferences.add_manual(path, {"title": "Démo", "kind": "speaker", "url": url,
                                          "deadline": "2026-12-15", "event_date": "2027-02-01"})
            conferences.save([conferences.Call(url, "Unverified", "speaker", "RSS / Atom"),
                              conferences.Call(url, "Demo", "speaker", "Confs.tech",
                                               "2026-12-01", "2027-02-01")], path)
            row, = conferences.list_calls(path, 2027)
            self.assertEqual((row["title"], row["status"], row["deadline"], row["topic"]),
                             ("Démo", "saved", "2026-12-15", "javascript"))

    def test_due_notifications_retry_failure_and_deduplicate_delivery(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "conferences.sqlite3"
            due = conferences.Call("https://example.org/pitch", "Pitch", "pitch", "Ajout manuel", "2027-02-12")
            unknown = conferences.Call("https://example.org/unknown", "Unknown", "pitch", "RSS / Atom")
            conferences.save([due, unknown], path)
            for row in (due, unknown):
                conferences.set_status(path, row.kind, row.url, "saved")
            today = date(2027, 2, 1)
            with patch("jobwatch.telegram.send_message", side_effect=[False, True]) as deliver:
                with self.assertRaises(ValueError):
                    conferences.notify_due(path, 2027, today)
                self.assertEqual(conferences.notify_due(path, 2027, today), 1)
                self.assertEqual(conferences.notify_due(path, 2027, today), 0)
                self.assertEqual(deliver.call_count, 2)
                self.assertNotIn("Unknown", deliver.call_args.args[0])

    def test_dry_run_does_not_create_database_or_notify(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "data" / "conferences.sqlite3"
            with patch("jobwatch.conferences.database", return_value=path), \
                 patch("jobwatch.conferences.collect", return_value=([], [])), \
                 patch("jobwatch.conferences.notify_due") as notify, patch("builtins.print"):
                self.assertEqual(conferences.run_scan(dry_run=True, notify=True), 0)
            self.assertFalse(path.parent.exists())
            notify.assert_not_called()
