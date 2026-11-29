import unittest
from datetime import date

from jobwatch.followups import add_business_days, build_followup_message, due_followups


class FollowupTests(unittest.TestCase):
    def test_business_day_deadline_skips_weekend(self):
        self.assertEqual(add_business_days(date(2026, 11, 20), 1), date(2026, 11, 23))

    def test_due_followup_is_returned_once_for_a_day(self):
        records = {"job-1": {"status": "Candidature envoyée", "next_followup_date": "2026-11-24"}}
        self.assertEqual(len(due_followups(records, date(2026, 11, 24))), 1)
        records["job-1"]["last_followup_reminder_date"] = "2026-11-24"
        self.assertEqual(due_followups(records, date(2026, 11, 24)), [])

    def test_followup_message_mentions_role_and_adem_when_relevant(self):
        subject, body = build_followup_message({"title": "React Engineer", "company": "Example", "cv_match_skills": "React, TypeScript", "adem_label": "ADEM", "zones_detectees": "Luxembourg"}, "Camille")
        self.assertIn("React Engineer", subject)
        self.assertIn("Bonjour Camille", body)
        self.assertIn("procédure accélérée ADEM", body)


if __name__ == "__main__":
    unittest.main()
