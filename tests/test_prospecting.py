import tempfile
import unittest
from pathlib import Path

from jobwatch.prospecting import (
    build_overpass_query,
    normalize_osm_element,
    parse_overpass,
    read_prospects,
    send_daily_digest,
    update_prospect,
    upsert_prospects,
)


class ProspectingTests(unittest.TestCase):
    def osm(self, ident, *, category="lawyer", country="LU", website=""):
        tags = {"name": f"Cabinet {ident}", "office": category, "addr:city": "Luxembourg"}
        if website:
            tags["website"] = website
        return {"type": "node", "id": ident, "lat": 49.6, "lon": 6.1,
                "timestamp": "2026-11-25T10:00:00Z", "tags": tags}

    def test_query_is_country_scoped_and_rejects_unknown_country(self):
        query = build_overpass_query("LU")
        self.assertIn('ISO3166-1"="LU', query)
        self.assertIn('"office"', query)
        with self.assertRaises(ValueError):
            build_overpass_query("ZZ")

    def test_missing_website_is_labeled_as_unlisted_not_confirmed_absent(self):
        record = normalize_osm_element(self.osm(1), "LU")
        self.assertEqual(record["website_status"], "non_renseigne")
        self.assertIn("ne référence pas de site", record["outreach_draft"])
        self.assertIn("à vérifier", record["score_reasons"][0])
        self.assertGreaterEqual(record["potential_score"], 55)

    def test_parser_limits_records_and_ignores_unnamed_places(self):
        payload = {"elements": [self.osm(1), {"type": "node", "id": 2, "tags": {"shop": "bakery"}}, self.osm(3)]}
        self.assertEqual(len(parse_overpass(payload, "LU", limit=1)), 1)

    def test_digest_sends_at_most_five_sorted_prospects_once_per_day(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "leads.sqlite3"
            records = [normalize_osm_element(self.osm(i, category="lawyer" if i % 2 else "cafe"), "LU") for i in range(1, 9)]
            upsert_prospects(records, db)
            delivered = []
            ok, message = send_daily_digest(path=db, sender=lambda content: delivered.append(content) or True)
            self.assertTrue(ok)
            self.assertEqual(len(delivered), 1)
            self.assertIn("envoyé : 5 prospect(s)", message)
            self.assertIn("Sélection : 5 / 5", delivered[0])
            self.assertEqual(message.count("Fiche :"), 0)  # Source links are explicit and attributed.
            self.assertEqual(delivered[0].count("OpenStreetMap contributors"), 5)
            retry, reason = send_daily_digest(path=db, sender=lambda _content: self.fail("Must not send twice"))
            self.assertFalse(retry)
            self.assertIn("déjà réservé", reason)
            self.assertEqual(read_prospects(db)[0]["status"], "qualified")

    def test_prospect_status_can_be_suppressed_from_future_digests(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "leads.sqlite3"
            record = normalize_osm_element(self.osm(22), "LU")
            upsert_prospects([record], db)
            self.assertTrue(update_prospect(record["id"], status="do_not_contact", path=db))
            ok, message = send_daily_digest(path=db, sender=lambda _content: self.fail("Suppressed prospect must not be sent"))
            self.assertFalse(ok)
            self.assertIn("Aucun prospect", message)

    def test_active_website_receives_lower_site_gap_score(self):
        missing = normalize_osm_element(self.osm(31), "LU")
        present = normalize_osm_element(self.osm(32, website="example.org"), "LU")
        self.assertGreater(missing["potential_score"], present["potential_score"])
        self.assertEqual(present["website"], "https://example.org")

    def test_public_business_details_are_kept_without_contact_fields(self):
        element = self.osm(45)
        element["tags"].update({"opening_hours": "Mo-Fr 09:00-18:00", "capacity": "20",
                                "contact:email": "person@example.org", "phone": "+352000000"})
        record = normalize_osm_element(element, "LU")
        self.assertEqual(record["business_details"], {"Horaires": "Mo-Fr 09:00-18:00", "Capacité": "20"})
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "leads.sqlite3"
            upsert_prospects([record], db)
            saved = read_prospects(db)[0]
            self.assertEqual(saved["business_details"], record["business_details"])
            self.assertNotIn("person@example.org", str(saved))


if __name__ == "__main__":
    unittest.main()
