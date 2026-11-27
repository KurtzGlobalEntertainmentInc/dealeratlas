"""New/used/CPO separation, sales-side summaries, authorized transaction import."""
from datetime import datetime,timezone
from pathlib import Path
import csv
import tempfile
import unittest

from core import Dealer
from database import Repository
from inventory_crawl import extract_new_vehicles,extract_used_vehicles
from new_inventory import NewInventoryStore
from inventory_store import InventoryStore
from dealer_sales import summaries,published_price_moves
from authorized_sales import AuthorizedSales


class TestDealerInventoryAndSales(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.dir=Path(self.folder.name)
        self.repo=Repository(self.dir)
        self.repo.upsert_dealers([Dealer(name="Sample Ford",
                             website="https://sampleford.example.org/",city="Orlando")])
        self.dealer=self.repo.dealers()[0]
        self.new=NewInventoryStore(self.dir)
        self.used=InventoryStore(self.dir)
        self.actual=AuthorizedSales(self.dir)
    def tearDown(self):
        self.folder.cleanup()
    def test_explicit_new_condition_does_not_enter_used(self):
        page='''<script type="application/ld+json">
        {"@type":"Car","name":"2026 Ford F-150",
         "model":"F-150","brand":{"name":"Ford"},
         "vehicleModelDate":"2026","vehicleIdentificationNumber":"1FTFW1E52NFA12345",
         "itemCondition":"https://schema.org/NewCondition",
         "offers":{"price":48995},
         "url":"https://sampleford.example.org/new/Ford/F-150-2026.htm"}
        </script>'''
        url="https://sampleford.example.org/new-inventory/"
        self.assertEqual(extract_used_vehicles(page,url,self.dealer.website),[])
        cars=extract_new_vehicles(page,url,self.dealer.website)
        self.assertEqual(len(cars),1)
        self.assertEqual(cars[0]["condition"],"new")
        self.assertEqual(self.new.ingest(self.dealer,cars),1)
        self.assertEqual(self.used.count()["total"],0)
        self.assertEqual(self.new.count()["total"],1)

    def test_new_store_deduplicates_by_vin(self):
        record={"condition":"new","vin":"1FTFW1E52NFA12345","year":2026,
                "make":"Ford","model":"F-150","price":42000,
                "listing_url":"https://sampleford.example.org/new/2026-f150"}
        self.new.ingest(self.dealer,[record])
        record["price"]=41500
        self.new.ingest(self.dealer,[record])
        rows=self.new.listings()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["price"],41500)
        with self.new.connect() as db:
            self.assertGreaterEqual(db.execute(
                "SELECT COUNT(*) FROM new_inventory_price_history").fetchone()[0],1)

    def test_sales_advertisements_not_sold_units(self):
        record={"condition":"new","vin":"1FTFW1E52NFA12345","year":2026,
                "make":"Ford","model":"F-150","price":42000,
                "listing_url":"https://sampleford.example.org/new/2026-f150"}
        self.new.ingest(self.dealer,[record])
        report=summaries(self.new.listings(),self.dealer.id)
        self.assertEqual(report["new"]["indexed"],1)
        self.assertEqual(report["new"]["reconfirmed"],1)
        self.assertEqual(report["new"]["sum_asking"],42000)
        self.assertEqual(self.actual.metrics(self.dealer.id),{})

    def test_authorized_sales_csv_ignores_customer_pii(self):
        path=self.dir/"authorized_sales.csv"
        with path.open("w",encoding="utf-8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=(
                "dealer_id","date_sold","condition","vin","stock",
                "sale_price","front_gross","back_gross",
                "customer_name","customer_email"))
            writer.writeheader()
            writer.writerow({
                "dealer_id":self.dealer.id,"date_sold":"2026-11-15",
                "condition":"new","vin":"1FTFW1E52NFA12345","stock":"NEW123",
                "sale_price":"42990","front_gross":"850","back_gross":"320",
                "customer_name":"Do Not Store","customer_email":"private@example.com"})
        result=self.actual.import_csv(path)
        self.assertEqual(result["imported_or_updated"],1)
        self.assertEqual(self.actual.total(),1)
        metrics=self.actual.metrics(self.dealer.id)
        self.assertEqual(metrics["new"]["sold_units"],1)
        self.assertEqual(metrics["new"]["sales_revenue"],42990)
        with self.actual.connect() as db:
            schema=[x["name"] for x in db.execute(
                "PRAGMA table_info(authorized_vehicle_sales)")]
        self.assertNotIn("customer_email",schema)
        self.assertNotIn("customer_name",schema)
        # Repeat import is an upsert, not a duplicate sale.
        self.actual.import_csv(path)
        self.assertEqual(self.actual.total(),1)

    def test_invalid_or_unattributed_sales_rejected(self):
        path=self.dir/"bad_sales.csv"
        with path.open("w",encoding="utf-8",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=(
                "dealer_id","date_sold","condition","vin","sale_price"))
            writer.writeheader()
            writer.writerow({
                "dealer_id":"not-a-real-dealer","date_sold":"2026-11-15",
                "condition":"new","vin":"1FTFW1E52NFA12345","sale_price":"12990"})
        result=self.actual.import_csv(path)
        self.assertEqual(result["rejected"],1)
        self.assertEqual(self.actual.total(),0)


if __name__=="__main__":
    unittest.main()
