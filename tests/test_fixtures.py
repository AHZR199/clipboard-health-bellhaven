"""Integrity checks for the fixed rehearsal snapshot, independent of the live site."""
from collections import Counter
from pathlib import Path
import json
import re
import unittest


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class PracticeDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sites = json.loads((FIXTURES / "locations.json").read_text())
        cls.accounts = json.loads((FIXTURES / "accounts.json").read_text())

    def test_public_snapshot_identity(self):
        self.assertEqual(len(self.sites), 35)
        self.assertEqual(len({row["url"] for row in self.sites}), 35)
        self.assertEqual(Counter(row["state"] for row in self.sites),
                         {"OH": 24, "MI": 5, "PA": 4, "IN": 2})
        for row in self.sites:
            with self.subTest(name=row["name"]):
                self.assertRegex(row["zip"], r"^\d{5}$")
                self.assertRegex(row["phone"], r"^\(\d{3}\) \d{3}-\d{4}$")
                slug = re.sub(r"[^a-z0-9]+", "-", row["name"].lower()).strip("-")
                self.assertEqual(row["url"],
                                 "https://analyst-assessment-production.up.railway.app/communities/" + slug)
                self.assertTrue(all(row.get(k) for k in ("city", "street", "administrator", "care")))

    def test_multiple_services_and_unbranded_site(self):
        multi = {s["city"]: s["care"].split(", ") for s in self.sites if ", " in s["care"]}
        self.assertEqual(multi, {city: ["Assisted Living", "Memory Support"]
                                 for city in ("Erie", "Findlay")})
        self.assertIn("Amberly Manor", {s["name"] for s in self.sites})

    def test_practice_links_and_billing(self):
        by_id = {a["id"]: a for a in self.accounts}
        self.assertEqual(len(self.accounts), len(by_id))
        self.assertEqual(by_id["P1"]["name"], "Bellhaven Senior Living")
        for account in self.accounts:
            if account["parent_id"] is not None:
                self.assertIn(account["parent_id"], by_id)
        self.assertEqual(by_id["F001"]["outstanding_ar"], 0)
        self.assertGreater(by_id["F001"]["lifetime_revenue"], 0)
        self.assertGreater(by_id["F002"]["outstanding_ar"], 0)
        self.assertGreater(by_id["F002"]["lifetime_revenue"], 0)
        self.assertEqual(by_id["F005"]["name"], by_id["F105"]["name"])
        self.assertEqual({s["city"] for s in self.sites} - {a["city"] for a in self.accounts},
                         {"Marietta", "Chesterton", "Findlay"})
