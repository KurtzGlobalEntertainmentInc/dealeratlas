"""Regression checks for dealer inventory, certification and price comparisons."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from core import Dealer
from inventory_crawl import extract_used_vehicles
from inventory_store import InventoryStore, clean_vin, integer
from market_pricing import model_key, evaluate_one, segment


def row(vin, dealer, price=25000, year=2023, mileage=32000,
        make="Toyota",model="RAV4",condition="used"):
    return {
      "id":vin, "dealer_id":dealer,"dealership":"Dealer "+dealer,
      "vin":vin, "year":year, "price":price, "mileage":mileage,
      "make":make,"model":model,"trim":"XLE",
      "condition":condition,"availability":"https://schema.org/InStock",
      "status":"listed","last_seen_utc":datetime.now(timezone.utc).isoformat(),
      "listing_url":"https://example.org/used/"+vin,
    }


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.store=InventoryStore(self.dir.name)
        self.dealer=Dealer(name="Sample Toyota",city="Orlando",
                           website="https://example.org",id="toyota1")
    def tearDown(self):
        self.dir.cleanup()
    def test_vin_validation(self):
        self.assertEqual(clean_vin("5TDKZRFH0NS100001"),"5TDKZRFH0NS100001")
        self.assertEqual(clean_vin("INVALID"),"")
        self.assertEqual(clean_vin("5TDKZRFH0NS10000I"),"")
    def test_price_parser(self):
        self.assertEqual(integer("$25,450"),25450)
        self.assertIsNone(integer("not available"))
    def test_ingest_and_history(self):
        v={"vin":"5TDKZRFH0NS100001","year":2022,"make":"Toyota",
           "model":"Highlander XLE Mileage:","price":24880,"condition":"certified",
           "mileage":33000,"listing_url":"https://example.org/certified/vehicle"}
        self.assertEqual(self.store.ingest(self.dealer,[v]),1)
        found=self.store.listings()
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]["condition"],"certified")
        self.assertEqual(found[0]["model"],"Highlander XLE")
        with self.store.connect() as db:
            count=db.execute("SELECT COUNT(*) FROM inventory_price_history").fetchone()[0]
        self.assertEqual(count,1)
    def test_no_new_vehicles(self):
        self.assertEqual(self.store.ingest(self.dealer,[{
            "vin":"5TDKZRFH0NS100001","year":2024,"make":"Toyota","model":"RAV4",
            "price":28000,"condition":"new","listing_url":"https://example.org/new"
        }]),0)
    def test_same_vin_different_dealer(self):
        src={"vin":"5TDKZRFH0NS100001","year":2022,"make":"Toyota",
             "model":"RAV4","price":24000,"condition":"used",
             "listing_url":"https://example.org/used/1"}
        self.store.ingest(self.dealer,[src])
        dealer2=Dealer(name="Other Toyota",website="https://other.org",id="toyota2")
        self.store.ingest(dealer2,[src])
        self.assertEqual(self.store.count()["total"],2)
    def test_certified_json_ld_url(self):
        html="""<script type="application/ld+json">
        {"@type":"Car","name":"2022 Toyota RAV4 XLE",
         "vehicleIdentificationNumber":"5TDKZRFH0NS100001",
         "vehicleModelDate":"2022","brand":{"name":"Toyota"},"model":"RAV4",
         "itemCondition":"https://schema.org/UsedCondition",
         "offers":{"price":"25995","availability":"https://schema.org/InStock"},
         "url":"https://example.org/vehicle-info/certified-2022-toyota-rav4"}
         </script>"""
        vehicles=extract_used_vehicles(html,"https://example.org/used/",
                                        "https://example.org/")
        self.assertEqual(len(vehicles),1)
        self.assertEqual(vehicles[0]["condition"],"certified")
    def test_new_listing_is_excluded(self):
        html="""<script type="application/ld+json">
        {"@type":"Car","name":"2026 Toyota RAV4 XLE",
         "vehicleIdentificationNumber":"5TDKZRFH0NS100001",
         "vehicleModelDate":"2026","brand":{"name":"Toyota"},"model":"RAV4",
         "itemCondition":"https://schema.org/NewCondition",
         "url":"https://example.org/new/2026-rav4"}
         </script>"""
        self.assertEqual(extract_used_vehicles(html,"https://example.org/new/",
                         "https://example.org/"),[])


class ValuationTests(unittest.TestCase):
    def test_distinct_submodels(self):
        self.assertNotEqual(model_key("Bronco Sport Big Bend"),
                            model_key("Bronco Badlands"))
        self.assertNotEqual(model_key("Corolla Cross LE"),
                            model_key("Corolla LE"))
        self.assertNotEqual(model_key("Grand Cherokee L Limited"),
                            model_key("Grand Cherokee Limited"))
    def test_asking_price_signal(self):
        target=row("target","buyer",price=23500)
        pool=[row("peer"+str(i),"dealer"+str(i),price=28000+i*100,
                  mileage=31000) for i in range(8)]
        result=evaluate_one(target,pool,datetime.now(timezone.utc))
        self.assertIsNotNone(result["market_estimate"])
        self.assertGreaterEqual(result["comp_count"],4)
        self.assertLess(result["gap_pct"],-5)
        self.assertIn(result["confidence"],("Low","Medium","High"))
    def test_not_enough_dealers(self):
        target=row("target","dealer_a")
        peers=[row("peer"+str(i),"dealer_b") for i in range(5)]
        outcome=evaluate_one(target,peers,datetime.now(timezone.utc))
        self.assertEqual(outcome["deal_rating"],"Not rated")
    def test_zero_price_not_a_bargain(self):
        target=row("target","buyer",price=1200)
        pool=[row("peer"+str(i),"dealer"+str(i)) for i in range(9)]
        outcome=evaluate_one(target,pool,datetime.now(timezone.utc))
        self.assertEqual(outcome["deal_rating"],"Not rated")
    def test_model_segmentation(self):
        r=row("v","d",model="Bronco Sport Big Bend",make="Ford")
        self.assertEqual(segment(r),("ford","bronco sport"))


if __name__=="__main__":
    unittest.main()
