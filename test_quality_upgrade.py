"""Regression tests for Dealer Atlas provenance, dealer identity and VIN observations."""
from __future__ import annotations
import csv
import tempfile
import unittest
from pathlib import Path

from core import Dealer
from database import Repository
from inventory_store import InventoryStore
from new_inventory import NewInventoryStore
from inventory_intelligence import InventoryIntelligence
from vin_enrichment import VINDecoder


VIN="1FTFW1E52NFA12345"
VIN2="1FMUK7DH0VGA01213"


class QualityUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.repo=Repository(self.root)
        self.repo.upsert_dealers([
            Dealer("Ford Central",city="Orlando",website="https://ford1.example.com"),
            Dealer("Ford Central",city="Orlando",website="https://ford2.example.com"),
        ])
        self.dealers=self.repo.dealers()
        self.a,self.b=self.dealers[:2]
        self.quality=InventoryIntelligence(self.root)
        self.used=InventoryStore(self.root)
        self.new=NewInventoryStore(self.root)
        self.decoder=VINDecoder(self.root)
    def tearDown(self):
        self.temp.cleanup()

    def record(self,kind="used",vin=VIN,price=20000):
        return {
            "vin":vin,"year":2024,"make":"Ford","model":"F-150",
            "trim":"XLT","price":price,"mileage":12000,
            "condition":kind,"listing_url":"https://ford1.example.com/vehicle/"+vin,
            "stock":"A-123"
        }

    def test_dealership_duplicates_are_review_flags_not_merges(self):
        self.quality.evaluate_dealers()
        q=self.quality.quality()
        self.assertEqual(len(q),2)
        self.assertEqual(len(self.repo.dealers()),2)
        self.assertTrue(all(x["duplicate_count"]==1 for x in q))
        self.assertTrue(all("review" in x["status"].lower() for x in q))

    def test_manual_verification_requires_source_url(self):
        with self.assertRaises(ValueError):
            self.quality.set_review(self.a.id,"verified-franchise","", "")
        self.quality.set_review(self.a.id,"verified-franchise",
                                "https://ford.com/dealer-locator","Manually reviewed")
        q=self.quality.quality(self.a.id)
        self.assertEqual(q["status"],"Manually verified franchise")
        self.assertEqual(q["review_url"],"https://ford.com/dealer-locator")
        self.assertIn("Manually",q["review_note"])

    def test_review_never_deletes_dealers(self):
        self.quality.set_review(self.a.id,"not-a-franchise","","Listed as candidate")
        self.assertIsNotNone(self.repo.dealer(self.a.id))
        self.assertEqual(self.quality.quality(self.a.id)["status"],"Manually rejected")

    def test_used_price_observations_and_change_capture(self):
        self.used.ingest(self.a,[self.record(price=21000)])
        self.used.ingest(self.a,[self.record(price=19750)])
        row=self.used.listings()[0]
        record=self.quality.lifecycle("preowned",row["id"])
        self.assertGreaterEqual(record["observation_count"],2)
        self.assertEqual(record["price_reductions"],1)
        self.assertEqual(record["price_increases"],0)
        self.assertGreaterEqual(len(record["distinct_price_steps"]),2)
        self.assertNotIn("sold",record)

    def test_backfill_does_not_duplicate_live_observation(self):
        self.used.ingest(self.a,[self.record(price=21000)])
        with self.quality.connect() as db:
            original=db.execute(
                "SELECT count(*) FROM inventory_observations").fetchone()[0]
        self.quality.migrate_price_only_history()
        with self.quality.connect() as db:
            migrated=db.execute(
                "SELECT count(*) FROM inventory_observations").fetchone()[0]
        self.assertEqual(original,migrated)

    def test_new_inventory_observation(self):
        self.new.ingest(self.a,[self.record(kind="new",price=48000)])
        row=self.new.listings()[0]
        history=self.quality.lifecycle("new",row["id"])
        self.assertEqual(history["observation_count"],1)
        self.assertEqual(history["observations"][0]["evidence_type"],"live-collection")

    def test_same_vin_multiple_sellers_flagged_not_sold(self):
        self.used.ingest(self.a,[self.record(price=21000)])
        self.used.ingest(self.b,[self.record(price=21500)])
        item=self.used.listings()[0]
        history=self.quality.lifecycle("preowned",item["id"])
        self.assertEqual(len(history["other_dealer_appearances"]),1)
        report=self.quality.export_vin_overlap_report()
        self.assertEqual(report["flagged_vins"],1)
        self.assertEqual(report["report_rows"],2)
        self.assertTrue(Path(report["file"]).exists())

    def test_new_used_same_store_conflict_flagged(self):
        self.used.ingest(self.a,[self.record(price=21000)])
        self.new.ingest(self.a,[self.record(kind="new",price=40000)])
        self.assertEqual(self.quality.summary()["same_store_new_used_conflict"],1)

    def test_quality_coverage_metrics(self):
        self.used.ingest(self.a,[self.record(price=21000)])
        self.quality.evaluate_dealers()
        self.assertEqual(self.quality.summary()["listing_count"],1)
        self.assertEqual(self.quality.summary()["vin_coverage_pct"],100.0)
        path=self.quality.export_report()
        with path.open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),2)

    def test_vin_decoder_interpretation(self):
        item={
            "Results":[{
              "Make":"FORD","Model":"F-150","ModelYear":"2024",
              "Trim":"XLT","BodyClass":"Pickup",
              "DriveType":"4x4","FuelTypePrimary":"Gasoline",
              "ErrorCode":"0","ErrorText":"0 - VIN decoded clean. Check Digit is correct."
            }]
        }
        record,status=VINDecoder.interpret(item)
        self.assertEqual(status,"decoded")
        self.assertEqual(record["model"],"F-150")
        self.assertEqual(record["fuel_type"],"Gasoline")

    def test_vin_decoder_uses_supplied_client_not_network(self):
        class FakeResponse:
            url="https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/"+VIN
            def raise_for_status(self):pass
            def json(self):return {
                "Results":[{"Make":"FORD","Model":"F-150","ModelYear":"2024",
                            "ErrorCode":"0","BodyClass":"Pickup"}]}
        class FakeSession:
            calls=[]
            def get(self,url,params,timeout,headers):
                self.calls.append((url,params))
                return FakeResponse()
        fake=FakeSession()
        result=self.decoder.decode_one(VIN,2024,fake)
        self.assertEqual(result["result_status"],"decoded")
        self.assertEqual(result["vehicle_make"],"FORD")
        self.assertEqual(len(fake.calls),1)
        self.assertEqual(self.decoder.cached(VIN)["model_year"],"2024")

    def test_vin_mismatch_is_flag_only(self):
        self.used.ingest(self.a,[self.record(price=21000)])
        self.decoder.record(VIN,{"make":"FORD","model":"F-150",
             "model_year":"2019","error_code":"0"},"https://vpic.nhtsa.dot.gov/",
             "decoded")
        self.assertEqual(self.decoder.potential_mismatch_count(),1)
        self.assertEqual(self.used.listings()[0]["year"],2024)


if __name__=="__main__":
    unittest.main()
