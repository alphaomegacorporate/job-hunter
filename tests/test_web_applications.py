import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jobwatch.web import read_applications, save_applications


class ApplicationStoreTests(unittest.TestCase):
    def test_application_states_persist_as_utf8_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "applications.json"
            expected = {"stable-job-id": {"status": "Candidature préparée", "updated_at": "2026-11-24T08:00", "notes": "Relancer après échange", "recruiter_contact": {"name": "Recruiter", "role": "Talent Acquisition", "channel": "LinkedIn", "last_contact": "2026-11-24"}, "pack_directory": "packs/example"}}
            with patch("jobwatch.web.APPLICATIONS", path):
                save_applications(expected)
                self.assertEqual(read_applications(), expected)
                self.assertFalse(path.with_suffix(".json.tmp").exists())


if __name__ == "__main__":
    unittest.main()
