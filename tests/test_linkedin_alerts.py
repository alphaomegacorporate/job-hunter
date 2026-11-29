import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from jobwatch.linkedin import collect_alert_emails, search_links


class LinkedInAlertTests(unittest.TestCase):
    def test_search_links_cover_each_configured_term_and_location(self):
        links = search_links()
        self.assertEqual(len(links), len(config.LINKEDIN_SEARCH_TERMS) * len(config.LINKEDIN_SEARCH_LOCATIONS))
        self.assertTrue(all("f_TPR=r604800" in item["url"] for item in links))

    def test_local_eml_alerts_are_extracted_without_credentials(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "alert.eml"
            path.write_text(
                "From: jobs-noreply@linkedin.com\nSubject: Job alert\nContent-Type: text/html; charset=utf-8\n\n"
                '<a href="https://www.linkedin.com/jobs/view/123/?trackingId=abc">React Developer</a>',
                encoding="utf-8",
            )
            jobs = collect_alert_emails(Path(temporary))
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "React Developer")
        self.assertEqual(jobs[0]["link"], "https://www.linkedin.com/jobs/view/123/")


if __name__ == "__main__":
    unittest.main()
