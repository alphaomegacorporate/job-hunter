import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import config
from jobwatch.normalize import normalize_job
from jobwatch.normalize import normalize_url
from jobwatch.profile import candidate_compatibility
from jobwatch.profile import clean_imported_title
from jobwatch.web import _main_location
from jobwatch.app import draft_email


class ProfileFitTests(unittest.TestCase):
    def test_cv_stack_role_passes_default_threshold(self):
        title = "Full-Stack React Developer"
        summary = "React, Node.js, Laravel, TypeScript, Docker; remote Europe"
        fit, reasons = candidate_compatibility(title, summary)
        self.assertGreaterEqual(fit, 70)
        self.assertIn("react", reasons)
        self.assertTrue(normalize_job({"title": title, "summary": summary, "source": "test", "link": "https://example.org/1"}))

    def test_unrelated_family_is_rejected(self):
        job = normalize_job({"title": "Data Scientist", "summary": "Python and analytics, Remote", "source": "test", "link": "https://example.org/2"})
        self.assertEqual(job, {})

    def test_unmatched_java_backend_is_rejected(self):
        job = normalize_job({"title": "Full-Stack Java / Spring Boot Developer", "summary": "Java, Spring Boot, TypeScript, Remote", "source": "test", "link": "https://example.org/3"})
        self.assertEqual(job, {})

    def test_unmatched_dotnet_backend_is_rejected(self):
        job = normalize_job({"title": "Full-Stack (.NET/React) Developer", "summary": "React, .NET, Remote Europe", "source": "test", "link": "https://example.org/9"})
        self.assertEqual(job, {})

    def test_generic_engineer_with_only_one_profile_skill_is_below_threshold(self):
        job = normalize_job({"title": "Software Engineer - React", "summary": "Remote Europe", "source": "test", "link": "https://example.org/8"})
        self.assertEqual(job, {})

    def test_senior_title_penalizes_level_fit(self):
        score, _ = candidate_compatibility("Senior React Full-Stack Developer", "React, remote Europe")
        self.assertLess(score, 70)

    def test_threshold_can_be_raised(self):
        title, summary = "React Developer", "React TypeScript permanent role, Remote Europe"
        fit, _ = candidate_compatibility(title, summary)
        with patch.object(config, "MIN_PROFILE_MATCH", fit + 1):
            job = normalize_job({"title": title, "summary": summary, "source": "test", "link": "https://example.org/4"})
        self.assertEqual(job, {})

    def test_flutter_in_description_does_not_discard_react_role(self):
        job = normalize_job({"title": "React Developer", "summary": "React, TypeScript, remote Europe. Flutter is not required.", "source": "test", "link": "https://example.org/5"})
        self.assertTrue(job)

    def test_stage_three_engineering_level_is_not_internship(self):
        job = normalize_job({"title": "Stage 3 Full-Stack Developer", "summary": "React, Node.js, TypeScript, permanent role, remote Europe", "source": "test", "link": "https://example.org/6"})
        self.assertTrue(job)

    def test_internship_title_is_rejected(self):
        job = normalize_job({"title": "React Developer Internship", "summary": "React, TypeScript, remote Europe", "source": "test", "link": "https://example.org/7"})
        self.assertEqual(job, {})

    def test_tracking_parameters_are_removed_from_canonical_url(self):
        self.assertEqual(normalize_url("https://jobs.example/role?utm_source=x&trk=abc&refId=4&id=8"), "https://jobs.example/role?id=8")

    def test_expired_posting_is_filtered_by_configured_maximum_age(self):
        old_date = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
        raw = {"title": "React Full-Stack Developer", "summary": "React, Node.js, TypeScript, remote Europe", "source": "test", "link": "https://example.org/old", "published": old_date}
        with patch.object(config, "MAX_JOB_AGE_DAYS", 30), patch.object(config, "EXCLUDE_STALE_JOBS", True):
            self.assertEqual(normalize_job(raw), {})

    def test_luxembourg_adem_and_explicit_relocation_are_labeled(self):
        raw = {"title": "Full-Stack React Developer", "summary": "React, TypeScript, visa sponsorship and relocation to Luxembourg", "source": "test", "link": "https://example.org/lux"}
        job = normalize_job(raw)
        self.assertTrue(job["adem_eligible"])
        self.assertTrue(job["relocation_explicit"])
        self.assertEqual(job["relocation_status"], "Relocation / Visa / Remote Friendly")
        self.assertIn("ADEM", job["adem_status"])

    def test_scraped_metadata_is_removed_from_imported_title(self):
        raw = "Last year Frontend Engineer (Next.js | React) 50-100% Place of work : Dällikon Workload : 50 – 100% Contract type : Permanent position Digt AG Is this job relevant to you?"
        self.assertEqual(clean_imported_title(raw), "Frontend Engineer (Next.js | React)")
        self.assertEqual(_main_location({"title": raw, "zones_detectees": "International / Non précisé"})[0], "Suisse")

    def test_email_draft_mentions_only_matched_cv_skills(self):
        job = {"title": "React Developer", "source": "Board", "link": "https://example.org/role", "cv_match_skills": "react, typescript"}
        with patch.object(config, "CANDIDATE_NAME", "Candidate"), patch.object(config, "CANDIDATE_PHONE", ""), patch.object(config, "CANDIDATE_EMAIL", ""), patch.object(config, "CANDIDATE_LINKEDIN", ""), patch.object(config, "CANDIDATE_GITHUB", ""), patch.object(config, "CANDIDATE_WEBSITE", ""), patch.object(config, "CANDIDATE_CV_PATH", ""):
            subject, body = draft_email(job)
        self.assertEqual(subject, "Candidature — React Developer")
        self.assertIn("React, TypeScript", body)
        self.assertNotIn("Laravel", body)


if __name__ == "__main__":
    unittest.main()
