"""Synthetic-only regression tests for reporting, safe imports and local API."""
import csv
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer

from core import Dealer
from database import Repository
from demo_seed import seed
from authorized_inventory_import import import_authorized_inventory,parse_records
from local_api import ResearchAPI,create_handler
from research_reporting import ReportSuite


class SuiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.folder=Path(self.tmp.name)
        seed(self.folder)
    def tearDown(self):
        self.tmp.cleanup()
    def test_reports_are_local_and_labeled(self):
        suite=ReportSuite(self.folder)
        county=suite.county_brief("Orange")
        self.assertTrue(county.exists())
        text=county.read_text()
        self.assertIn("Florida publicly indexed",text)
        self.assertIn("not",text.lower())
        self.assertIn("SAMPLE",text)
        dealers=Repository(self.folder).dealers()
        compare=suite.dealer_comparison(dealers[:2])
        self.assertIn("Dealership Comparison",compare.read_text())
        watch=suite.watchlist_brief()
        self.assertIn("Competitor Watchlist",watch.read_text())
    def test_local_api_filters_no_contact_records(self):
        api=ResearchAPI(self.folder)
        items=api.route("/v1/dealers?county=Orange")
        self.assertEqual(len(items["items"]),1)
        self.assertNotIn("email",str(items))
        self.assertEqual(api.route("/v1/inventory?condition=new&limit=2")["limit"],2)
        self.assertEqual(len(api.route("/v1/inventory?condition=new&limit=2")["items"]),2)
        self.assertIn("error",api.route("/v1/inventory?condition=retail"))
        self.assertEqual(len(api.route("/v1/counties")["items"]),67)
        self.assertRaises(LookupError,api.route,"/v1/private-notes")
    def test_http_api_requires_token_and_blocks_posts(self):
        token="test-session-key"
        server=ThreadingHTTPServer(("127.0.0.1",0),
                                   create_handler(ResearchAPI(self.folder),token))
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            conn.request("GET","/v1/health")
            response=conn.getresponse();response.read()
            self.assertEqual(response.status,401)
            conn.request("GET","/v1/health",headers={
                "Authorization":"Bearer "+token})
            response=conn.getresponse();data=json.loads(response.read())
            self.assertEqual(response.status,200)
            self.assertEqual(data["status"],"ok")
            conn.request("POST","/v1/dealers",headers={
                "Authorization":"Bearer "+token})
            response=conn.getresponse();response.read()
            self.assertEqual(response.status,405)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    def test_authorized_feed_rejects_customer_data_and_bad_urls(self):
        dealer=Repository(self.folder).dealers()[0]
        file=self.folder/"authorized.csv"
        with file.open("w",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=[
                "Year","Make","Model","Condition","Stock Number","Price",
                "Listing URL","Customer Reference"])
            writer.writeheader()
            writer.writerow({
                "Year":2026,"Make":"Ford","Model":"F-150","Condition":"new",
                "Stock Number":"S-2026","Price":"31995",
                "Listing URL":"https://northgate.invalid/used/sample",
                "Customer Reference":"SYNTHETIC-CUSTOMER-TEST-ID"})
            writer.writerow({
                "Year":2023,"Make":"Ford","Model":"Explorer","Condition":"used",
                "Stock Number":"S-2023","Price":"22999",
                "Listing URL":"notaurl","Customer Reference":"SYNTHETIC-CUSTOMER-TEST-ID"})
        accepted,rejected=parse_records(file)
        self.assertEqual(len(accepted),1)
        self.assertEqual(len(rejected),1)
        self.assertNotIn("Customer Reference",accepted[0])
        imported=import_authorized_inventory(self.folder,dealer.id,file)
        self.assertEqual(imported["accepted"],1)
        self.assertEqual(imported["rejected"],1)
        self.assertNotIn("SYNTHETIC-CUSTOMER-TEST-ID",str(imported))
    def test_demo_is_idempotent_and_not_live(self):
        again=seed(self.folder)
        self.assertTrue(again["already_initialized"])
        all_dealers=Repository(self.folder).dealers()
        self.assertEqual(len(all_dealers),3)
        self.assertTrue(all("SAMPLE" in d.name for d in all_dealers))


if __name__=="__main__":
    unittest.main()
