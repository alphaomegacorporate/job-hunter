import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.healthcheck import run_healthcheck


class HealthcheckTests(unittest.TestCase):
    def test_valid_local_files_pass_without_web_probe(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "config.py").write_text("VALUE = 1\n", encoding="utf-8")
            (root / "seen_jobs.json").write_text("[]", encoding="utf-8")
            (root / "applications.json").write_text("{}", encoding="utf-8")
            (root / "pending_notifications.json").write_text("[]", encoding="utf-8")
            self.assertEqual(run_healthcheck(root, check_web=False), [])

    def test_invalid_state_json_is_reported(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "config.py").write_text("VALUE = 1\n", encoding="utf-8")
            (root / "applications.json").write_text("{broken", encoding="utf-8")
            errors = run_healthcheck(root, check_web=False)
            self.assertTrue(any("applications.json" in error for error in errors))

    def test_web_endpoint_is_probed_when_requested(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def read(self): return b'{"running": false}'
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "config.py").write_text("VALUE = 1\n", encoding="utf-8")
            with patch("scripts.healthcheck.urllib.request.urlopen", return_value=Response()):
                self.assertEqual(run_healthcheck(root), [])


if __name__ == "__main__":
    unittest.main()
