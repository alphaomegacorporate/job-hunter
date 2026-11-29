import unittest
from types import SimpleNamespace
from unittest.mock import patch

from jobwatch.collectors import _ats_board_url, _collect_ats_board


class PublicAtsCollectorTests(unittest.TestCase):
    def test_endpoints_use_employer_public_board_ids(self):
        self.assertIn("/boards/demo/jobs?content=true", _ats_board_url({"kind": "greenhouse", "company": "demo"}))
        self.assertIn("/postings/demo?mode=json", _ats_board_url({"kind": "lever", "company": "demo"}))
        self.assertIn("/job-board/demo", _ats_board_url({"kind": "ashby", "company": "demo"}))
        self.assertIn("/companies/demo/postings", _ats_board_url({"kind": "smartrecruiters", "company": "demo"}))
        self.assertEqual(_ats_board_url({"kind": "breezy", "company": "demo"}), "https://demo.breezy.hr/json")
        self.assertEqual(_ats_board_url({"kind": "recruitee", "company": "demo"}), "https://demo.recruitee.com/api/offers/")
        self.assertEqual(_ats_board_url({"kind": "teamtailor", "company": "demo"}), "https://demo.teamtailor.com/jobs.json")

    def test_greenhouse_job_normalization(self):
        payload = {"jobs": [{"title": "React Engineer", "absolute_url": "https://jobs.example/1", "content": "React Node.js", "location": {"name": "Remote - Europe"}, "departments": [{"name": "Engineering"}]}]}
        response = SimpleNamespace(json=lambda: payload)
        with patch("jobwatch.collectors.request", return_value=response):
            jobs = _collect_ats_board({"name": "Demo (Greenhouse)", "kind": "greenhouse", "company": "demo"})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Demo (Greenhouse)")
        self.assertIn("Remote - Europe", jobs[0]["summary"])

    def test_lever_job_normalization_and_date(self):
        payload = [{"text": "React Native Developer", "hostedUrl": "https://jobs.example/2", "descriptionPlain": "React Native and Expo", "categories": {"location": "Remote Europe", "commitment": "Full-time"}, "createdAt": 1795520000000}]
        response = SimpleNamespace(json=lambda: payload)
        with patch("jobwatch.collectors.request", return_value=response):
            jobs = _collect_ats_board({"name": "Demo (Lever)", "kind": "lever", "company": "demo"})
        self.assertEqual(len(jobs), 1)
        self.assertIn("2026-11", jobs[0]["published"])
        self.assertIn("Full-time", jobs[0]["summary"])

    def test_ashby_description_html_is_text(self):
        payload = {"jobs": [{"title": "Laravel Developer", "jobUrl": "https://jobs.example/3", "descriptionHtml": "<p>Laravel <b>PHP</b></p>", "location": "Luxembourg"}]}
        response = SimpleNamespace(json=lambda: payload)
        with patch("jobwatch.collectors.request", return_value=response):
            jobs = _collect_ats_board({"name": "Demo (Ashby)", "kind": "ashby", "company": "demo"})
        self.assertEqual(len(jobs), 1)
        self.assertIn("Laravel PHP", jobs[0]["summary"])
        self.assertNotIn("<p>", jobs[0]["summary"])

    def test_smartrecruiters_job_normalization(self):
        payload = {"content": [{"id": "role-1", "name": "React Developer", "location": {"city": "Luxembourg", "country": "LU"}, "releasedDate": "2026-11-24", "jobAd": {"sections": {"description": {"text": "React TypeScript"}}}}]}
        response = SimpleNamespace(json=lambda: payload)
        with patch("jobwatch.collectors.request", return_value=response):
            jobs = _collect_ats_board({"name": "Demo (SmartRecruiters)", "kind": "smartrecruiters", "company": "demo"})
        self.assertEqual(len(jobs), 1)
        self.assertIn("React TypeScript", jobs[0]["summary"])
        self.assertIn("jobs.smartrecruiters.com/demo/role-1", jobs[0]["link"])

    def test_recruitee_breezy_and_teamtailor_public_job_shapes(self):
        examples = [
            ("breezy", {"jobs": [{"name": "React Engineer", "url": "https://demo.breezy.hr/p/1", "description": "React", "location": "Remote"}]}),
            ("recruitee", {"offers": [{"title": "Laravel Developer", "careers_url": "https://demo.recruitee.com/o/1", "description": "Laravel PHP", "location": "Luxembourg"}]}),
            ("teamtailor", {"jobs": [{"title": "Node.js Engineer", "url": "https://demo.teamtailor.com/jobs/1", "body": "Node.js APIs", "location": "Luxembourg"}]}),
        ]
        for kind, payload in examples:
            with self.subTest(kind=kind), patch("jobwatch.collectors.request", return_value=SimpleNamespace(json=lambda: payload)):
                jobs = _collect_ats_board({"name": f"Demo ({kind})", "kind": kind, "company": "demo"})
            self.assertEqual(len(jobs), 1)
            self.assertTrue(jobs[0]["link"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
