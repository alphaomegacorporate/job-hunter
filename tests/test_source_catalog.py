import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jobwatch.source_catalog import active_boards, parse_catalog, refresh_catalog, read_catalog


class SourceCatalogTests(unittest.TestCase):
    def test_normalizes_common_directory_fields_and_deduplicates(self):
        rows = [
            {"ats_vendor": "greenhouse", "company_name": "OpenAI", "board_slug": "openai"},
            {"ats_vendor": "greenhouse", "company_name": "OpenAI duplicate", "board_slug": "openai"},
            {"platform": "ashby", "company": "Example", "token": "example"},
            {"vendor": "unsupported", "name": "Ignored", "slug": "ignored"},
        ]
        boards = parse_catalog(rows)
        self.assertEqual(len(boards), 2)
        self.assertEqual(boards[0]["kind"], "greenhouse")
        self.assertEqual(boards[1]["kind"], "ashby")

    def test_refresh_writes_normalized_catalog_atomically(self):
        response = type("Response", (), {
            "headers": {"content-type": "application/json"},
            "json": lambda self: [{"ats_vendor": "lever", "company_name": "Example", "board_slug": "example"}],
            "raise_for_status": lambda self: None,
        })()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            with patch("jobwatch.source_catalog.requests.get", return_value=response):
                self.assertEqual(refresh_catalog("https://data.example/catalog.json", path), 1)
            self.assertEqual(read_catalog(path)[0]["company"], "example")
            self.assertEqual(json.loads(path.read_text())["source"], "https://data.example/catalog.json")

    def test_luxembourg_named_employers_precede_global_batch(self):
        seed = [{"name": "Seed", "kind": "greenhouse", "company": "seed", "priority_zone": "International"}]
        with patch("jobwatch.source_catalog.config.ATS_BOARDS", seed), \
             patch("jobwatch.source_catalog.config.ATS_SCAN_LIMIT", 2), \
             patch("jobwatch.source_catalog.read_catalog", return_value=[
                 {"name": "Amazon Luxembourg (Ashby)", "kind": "ashby", "company": "amazonlu", "company_name": "Amazon Luxembourg"},
                 {"name": "Global Co (Lever)", "kind": "lever", "company": "global", "company_name": "Global Co"},
             ]):
            boards = active_boards(dry_run=True)
        self.assertEqual(len(boards), 2)
        self.assertEqual(boards[0]["company"], "amazonlu")
        self.assertEqual(boards[0]["priority_zone"], "Luxembourg")


if __name__ == "__main__":
    unittest.main()
