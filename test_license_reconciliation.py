"""Official license-source reconciliation remains manual and evidence based."""
import csv
import tempfile
import unittest
from pathlib import Path

from core import Dealer
from database import Repository
from florida_statewide import FloridaRegistry
from license_reconciliation import LicenseMatcher,compare_record


class LicenseMatchingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.folder=Path(self.tmp.name)
        self.repo=Repository(self.folder)
        self.good=Dealer(
            "Lakeland Ford Center",city="Lakeland",county="Polk",
            address="120 Main Street",website="https://lakeland.invalid")
        self.repo.upsert_dealers([self.good])
        self.good=self.repo.dealers()[0]
        path=self.folder/"flhsmv-source.csv"
        with path.open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=(
                "Dealer Name","County","Location City","Location Address",
                "License Type","License Number","Status"))
            writer.writeheader()
            writer.writerows([
                {"Dealer Name":"Lakeland Ford Center LLC","County":"Polk",
                 "Location City":"Lakeland","Location Address":"120 Main St",
                 "License Type":"VF","License Number":"VF-100",
                 "Status":"Active"},
                {"Dealer Name":"Lakeland Ford Center LLC","County":"Broward",
                 "Location City":"Fort Lauderdale","Location Address":"120 Main St",
                 "License Type":"VI","License Number":"VI-200",
                 "Status":"Active"},
                {"Dealer Name":"Lakeland Ford Center LLC","County":"Polk",
                 "Location City":"Lakeland","Location Address":"120 Main St",
                 "License Type":"VW","License Number":"VW-300",
                 "Status":"Active"},
            ])
        FloridaRegistry(self.folder).import_csv(
            path,"https://www.flhsmv.gov/test-snapshot/","2026-11-20")
        self.matcher=LicenseMatcher(self.folder)
    def tearDown(self):
        self.tmp.cleanup()

    def test_qualified_candidate_requires_manual_decision(self):
        suggested=self.matcher.suggest()
        self.assertEqual(len(suggested),1)
        self.assertEqual(suggested[0]["license_type"],"VF")
        self.assertEqual(suggested[0]["decision"],"Unreviewed")
        self.assertEqual(self.matcher.linked(),[])
        self.assertGreater(suggested[0]["score"],85)
        self.assertIn("address",suggested[0]["evidence"])

    def test_explicit_review_preserves_original_source_evidence(self):
        result=self.matcher.suggest()[0]
        self.matcher.decide(
            self.good.id,result["license_id"],"linked",
            "Compared storefront address with attributed public license record.")
        linked=self.matcher.linked(self.good.id)
        self.assertEqual(len(linked),1)
        self.assertEqual(linked[0]["license"]["source_date"],"2026-11-20")
        self.assertEqual(linked[0]["license"]["license_type"],"VF")
        self.assertIn("Compared",linked[0]["reviewer_note"])
        # A link does not change the original dealer's licensed-status fields.
        self.assertEqual(self.repo.dealer(self.good.id).review_status,"unreviewed")

    def test_reject_blocks_suggestion_and_cannot_cross_counties(self):
        result=self.matcher.suggest()[0]
        with self.assertRaises(ValueError):
            self.matcher.decide(self.good.id,result["license_id"],"linked")
        self.matcher.decide(
            self.good.id,result["license_id"],"rejected","Unrelated entity after source review.")
        self.assertEqual(self.matcher.suggest(),[])
        self.assertEqual(self.matcher.summary()["rejected"],1)

    def test_missing_address_caps_matching_confidence(self):
        fake=Dealer("Lakeland Ford Center",city="Lakeland",county="Polk",address="")
        entry=FloridaRegistry(self.folder).entries(license_type="VF")[0]
        result=compare_record(fake,entry)
        self.assertIsNotNone(result)
        self.assertLessEqual(result["score"],74)
        self.assertEqual(result["strength"],"Needs human review")


if __name__=="__main__":
    unittest.main()
