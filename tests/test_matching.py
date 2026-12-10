"""Matching checks that run on the sample accounts alone."""
import json
from pathlib import Path
import unittest
from matching import plan

DATA = Path(__file__).resolve().parents[1] / "data"


class SyntheticMatching(unittest.TestCase):
    """Offline policy regressions, independent of real account IDs or API access."""

    def setUp(self):
        root = DATA.parent / "fixtures"
        self.sites = json.loads((root / "locations.json").read_text())
        self.accounts = json.loads((root / "accounts.json").read_text())
        self.parent = next(a for a in self.accounts if a["id"] == "P1")
        self.loc = self.sites[0]
        self.account = next(a for a in self.accounts if a["id"] == "F001")

    def single(self, changes=None, contacts=()):
        account = dict(self.account, **(changes or {}))
        proposal, = plan([self.loc], [self.parent, account], contacts)
        return proposal

    def test_practice_has_every_decision_type(self):
        items = plan(self.sites, self.accounts)
        self.assertEqual({p["kind"] for p in items},
                         {"matched", "update", "create", "chow", "duplicate",
                          "missing", "ambiguous"})
        duplicate, = [p for p in items if p["kind"] == "duplicate"]
        self.assertEqual(duplicate["account"]["id"], "F105")
        self.assertEqual(duplicate["changes"],
                         {"status": "Inactive", "duplicate_of_account": "F005"})
        hold, = [p for p in items if p["kind"] == "ambiguous"]
        self.assertEqual(hold["location"]["city"], "Goshen")
        self.assertEqual(hold["changes"], {})

    def test_billing_truth_table_including_decimal_strings(self):
        for revenue, ar, expected in [
            (0, 0, "update"), (0, 42, "update"), (100, 0, "update"),
            (100, 8, "chow"), ("0.01", "0.01", "chow"), ("105.00", "0.00", "update")
        ]:
            with self.subTest(revenue=revenue, ar=ar):
                p = self.single({"lifetime_revenue": revenue, "outstanding_ar": ar})
                self.assertEqual(p["kind"], expected)
                if expected == "update":
                    self.assertEqual(p["changes"], {"parent_id": "P1"})
                else:
                    self.assertEqual(p["changes"]["parent_id"], "P1")
                    self.assertEqual(p["changes"]["name"], self.loc["name"])
                    self.assertNotIn("outstanding_ar", p["changes"])
                    self.assertNotIn("lifetime_revenue", p["changes"])

    def test_bad_billing_values_do_not_silently_authorize_a_move(self):
        for field, value in [("lifetime_revenue", -1), ("outstanding_ar", None),
                             ("lifetime_revenue", "invalid"), ("outstanding_ar", "NaN"),
                             ("lifetime_revenue", "Infinity")]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.single({field: value})

    def test_revenue_does_not_block_a_simple_rename_at_same_parent(self):
        p = self.single({"parent_id": "P1", "name": "Prior facility name",
                         "outstanding_ar": 540})
        self.assertEqual(p["kind"], "update")
        self.assertEqual(p["changes"], {"name": self.loc["name"]})

    def test_matching_pay_attention_to_contact_activity(self):
        contact = {"account_id": self.account["id"], "name": self.loc["administrator"]}
        for active in (True, False):
            with self.subTest(active=active):
                p = self.single({"street": "PO Box 222", "parent_id": "P1"},
                                [dict(contact, is_active=active)])
                self.assertEqual(p["kind"], "update" if active else "ambiguous")
                self.assertEqual(p["changes"], {"street": self.loc["street"]} if active else {})

    def test_distinct_names_same_address_same_score_are_held(self):
        a = dict(self.account, name="Acacia Residence")
        b = dict(self.account, id="F990", name="Birch Residence")
        for order in ([a, b], [b, a]):
            p, = plan([self.loc], [self.parent, *order])
            self.assertEqual(p["kind"], "ambiguous")
            self.assertEqual(p["changes"], {})
            self.assertEqual(set(p["candidates"]), {"F990", self.account["id"]})

    def test_same_name_different_state_does_not_cross_link(self):
        p = self.single({"state": "MI"})
        self.assertEqual(p["kind"], "create")
        self.assertIsNone(p["account"])

    def test_replaced_and_duplicate_accounts_are_not_reactivated(self):
        survivor = dict(self.account, id="F990", parent_id="P1")
        inactive = dict(self.account, id="F991", parent_id="P1", status="Inactive",
                        duplicate_of_account="F990")
        old = dict(self.account, chow_current_account="F990")
        p, = plan([self.loc], [self.parent, inactive, old, survivor])
        self.assertEqual(p["kind"], "matched")
        self.assertEqual(p["account"]["id"], "F990")

    def test_multiple_care_types_are_preserved_at_creation(self):
        findlay = next(l for l in self.sites if l["city"] == "Findlay")
        p, = plan([findlay], [self.parent])
        self.assertEqual(p["changes"]["care_type"], "Assisted Living")
        self.assertIn("Memory Support", p["changes"]["note"])

    def test_new_evidence_changes_identity_but_dictionary_order_does_not(self):
        before = self.single()
        after = self.single({"outstanding_ar": 50})
        reordered, = plan([dict(reversed(list(self.loc.items())))],
                          [dict(reversed(list(self.account.items()))), self.parent])
        self.assertNotEqual(before["id"], after["id"])
        self.assertEqual(before["id"], reordered["id"])

    def test_missing_or_multiple_parent_accounts_block_planning(self):
        for accounts in ([self.account], [self.account, self.parent, dict(self.parent, id="P9")]):
            with self.subTest(size=len(accounts)), self.assertRaises(ValueError):
                plan([self.loc], accounts)

    def test_two_public_listings_cannot_claim_the_same_account(self):
        with self.assertRaises(ValueError):
            plan([self.loc, dict(self.loc, url=self.loc["url"] + "-second")],
                 [self.parent, self.account])
