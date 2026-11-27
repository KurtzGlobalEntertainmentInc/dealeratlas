"""Comparable vehicle matching guards and published asking-price validation."""
from __future__ import annotations
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path

from inventory_store import InventoryStore
from core import Dealer
from database import Repository
from market_pricing import evaluate_one, fuel_family, strong_fuel_conflict, VERSION
from pricing_validation import validate


def row(i, dealer, vin="", condition="used", price=25000,
        trim="XLE", fuel="Gasoline"):
    return {
       "id":str(i),"dealer_id":dealer,"dealership":"Dealer "+dealer,
       "year":2024,"make":"Toyota","model":"RAV4",
       "trim":trim,"fuel":fuel,"price":price,"mileage":34000,
       "vin":vin,"condition":condition,"status":"listed",
       "availability":"https://schema.org/InStock",
       "last_seen_utc":datetime.now(timezone.utc).isoformat(),
       "listing_url":"https://example.com/cars/"+str(i),
    }


class MarketGuardTests(unittest.TestCase):
    def setUp(self):
        self.when=datetime.now(timezone.utc)

    def test_fuel_name_canonicalization(self):
        self.assertEqual(fuel_family("Premium Unleaded"),"gasoline")
        self.assertEqual(fuel_family("Electric Fuel System"),"electric")
        self.assertEqual(fuel_family("MHEV mild hybrid electric vehicle"),"hybrid")
        self.assertEqual(fuel_family("Diesel Fuel"),"diesel")
        self.assertFalse(strong_fuel_conflict("Gas","Regular gasoline"))
        self.assertTrue(strong_fuel_conflict("Diesel Fuel","Gasoline"))

    def test_avoids_same_vin_other_dealer(self):
        target=row("t","d0",vin="1FTFW1E52NFA12345")
        repeated=[row(i,"d"+str(i),vin="1FTFW1E52NFA12345",
                      price=24000+i*100) for i in range(1,9)]
        result=evaluate_one(target,repeated,self.when)
        self.assertEqual(result["deal_rating"],"Not rated")
        self.assertIsNone(result["market_estimate"])

    def test_excludes_wrong_fuel_type(self):
        target=row("t","d0",fuel="Electric")
        wrong=[row(i,"d"+str(i),fuel="Gasoline",price=24000+i*100)
               for i in range(1,10)]
        result=evaluate_one(target,wrong,self.when)
        self.assertEqual(result["deal_rating"],"Not rated")

    def test_caps_comps_per_other_dealership(self):
        target=row("t","d0")
        same_dealer=[row(i,"d1",price=25000+i*10)
                     for i in range(25)]
        other=[row(100+i,"d"+str(2+i),price=26000+i*40)
               for i in range(5)]
        outcome=evaluate_one(target,same_dealer+other,self.when)
        self.assertLessEqual(outcome["comp_count"],2+5)
        self.assertEqual(outcome["comp_dealers"],6)
        self.assertIsNotNone(outcome["market_estimate"])

    def test_trim_mismatch_downgrades_confidence(self):
        target=row("t","d0",trim="Platinum",price=23000)
        peers=[row(i,"d"+str(i),trim="XL",price=26000+i*100)
               for i in range(1,16)]
        result=evaluate_one(target,peers,self.when)
        self.assertEqual(result["confidence"],"Low")
        self.assertIn(result["deal_rating"],
                      ("Indicative below peers","Indicative near peers",
                       "Indicative above peers","Price needs verification"))

    def test_known_matching_trim_has_peer_support(self):
        target=row("t","d0",trim="XLE",price=23000)
        peers=[row(i,"d"+str(i),trim="XLE",price=26000+i*80)
               for i in range(1,17)]
        outcome=evaluate_one(target,peers,self.when)
        self.assertGreaterEqual(outcome["comp_count"],12)
        self.assertIn(outcome["confidence"],("High","Medium"))
        self.assertTrue(outcome["deal_rating"] in
            ("Good asking price","Great asking price","Near market"))

    def test_price_validation_honestly_labels_asking(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            repo=Repository(root)
            for i in range(5):
                repo.upsert_dealers([Dealer("Dealer "+str(i),city="Orlando",
                                  website="https://d"+str(i)+".example.com")])
            store=InventoryStore(root)
            for i,d in enumerate(repo.dealers()):
                item={
                    "vin":"1FTFW1E52NFA1234"+str(i),"year":2024,"make":"Toyota",
                    "model":"RAV4","trim":"XLE","price":25000+i*350,
                    "mileage":34000,"condition":"used",
                    "listing_url":d.website+"/used/rav4",
                }
                store.ingest(d,[item])
            out=validate(root,limit=10)
            self.assertEqual(out["method_version"],VERSION)
            self.assertEqual(out["sampled"],5)
            self.assertIn("NOT sold price",out["validation_type"])
            self.assertGreaterEqual(out["coverage_pct"],0)


if __name__=="__main__":
    unittest.main()
