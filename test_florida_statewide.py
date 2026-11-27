"""Florida licensing and 67-county coverage regression tests (no network)."""
import csv
import tempfile
import unittest
from pathlib import Path
from florida_statewide import (
    FLORIDA_COUNTIES, FloridaRegistry, county_name, classify,
    column_mapping, RETAIL_LICENSE_TYPES
)
from core import COUNTY_GROUPS, Dealer

class FloridaCoverageTests(unittest.TestCase):
    def test_67_counties(self):
        self.assertEqual(len(FLORIDA_COUNTIES),67)
        self.assertEqual(len(set(FLORIDA_COUNTIES)),67)
        self.assertEqual(len(COUNTY_GROUPS["Florida statewide (67 counties)"]),67)
        self.assertEqual(county_name("Miami Dade County"),"Miami-Dade")
        self.assertEqual(county_name("St. Lucie"),"St. Lucie")
        self.assertEqual(county_name("Palm Beach"),"Palm Beach")
        self.assertEqual(county_name("not a real county"),"")
    def test_license_classification(self):
        self.assertEqual(classify("VF franchise motor vehicle"),"VF")
        self.assertEqual(classify("VI"),"VI")
        self.assertEqual(classify("Wholesale motor vehicle dealer"),"VW")
        self.assertEqual(classify("SF Service Facility"),"SF")
        self.assertEqual(classify("SD salvage"),"SD")
        self.assertEqual(classify("unclassified"),"")
    def test_import_with_source_and_separate_classes(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)
            registry=FloridaRegistry(folder)
            csvpath=folder/"state_official.csv"
            with csvpath.open("w",newline="",encoding="utf-8") as file:
                w=csv.DictWriter(file,fieldnames=(
                  "Dealer Name","County","Location City","Location Address",
                  "License Type","License Number","Status","State"))
                w.writeheader()
                w.writerows([
                    {"Dealer Name":"Sample Florida Ford",
                     "County":"Alachua","Location City":"Gainesville",
                     "Location Address":"123 Test Road","License Type":"VF",
                     "License Number":"VF-123","Status":"Active","State":"FL"},
                    {"Dealer Name":"Example Used Motors",
                     "County":"Miami-Dade","Location City":"Miami",
                     "Location Address":"456 Test Street","License Type":"VI",
                     "License Number":"VI-124","Status":"Active","State":"FL"},
                    {"Dealer Name":"Wholesale Company",
                     "County":"Orange","Location City":"Orlando",
                     "Location Address":"789 Test Way","License Type":"VW",
                     "License Number":"VW-125","Status":"Active","State":"FL"},
                    {"Dealer Name":"Out-of-state business",
                     "County":"Lake","License Type":"VF","State":"GA"},
                    {"Dealer Name":"Missing type","County":"Broward","State":"FL"},
                ])
            report=registry.import_csv(
                csvpath,"https://www.flhsmv.gov/example/","2026-11-26")
            self.assertEqual(report["accepted_or_updated"],3)
            self.assertEqual(report["skipped"],2)
            self.assertEqual(report["retail"],2)
            self.assertEqual(report["other"],1)
            summary=registry.summary()
            self.assertEqual(summary["franchise_licenses"],1)
            self.assertEqual(summary["independent_licenses"],1)
            self.assertEqual(summary["other_license_classes"],1)
            self.assertEqual(summary["counties_with_license_data"],3)
            self.assertFalse(summary["complete"])
            # Repeat imports update the original license, do not duplicate it.
            registry.import_csv(csvpath,"https://www.flhsmv.gov/example/")
            self.assertEqual(len(registry.entries()),3)
            self.assertEqual(len(registry.entries(county="Miami-Dade")),1)
            self.assertEqual(len(registry.entries(license_type="VF")),1)
    def test_reject_missing_source(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"dealers.csv"
            p.write_text("Dealer Name,County,License Type\nA,Lake,VF\n")
            with self.assertRaises(ValueError):
                FloridaRegistry(t).import_csv(p,"")
    def test_unpopulated_county_zero_does_not_mean_no_dealers(self):
        with tempfile.TemporaryDirectory() as t:
            records=FloridaRegistry(t).county_coverage()
            self.assertEqual(len(records),67)
            self.assertTrue(all(x["total"]==0 for x in records))
            self.assertEqual(FloridaRegistry(t).summary()["counties_with_license_data"],0)
    def test_export_does_not_call_unknown_license_counts_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry=FloridaRegistry(tmp)
            path=registry.export_coverage_audit(
                {"Baker":{"status":"source unavailable",
                          "source_endpoint":"https://overpass-api.de/api/interpreter",
                          "http_status":502,
                          "message":"Server returned 502"}},
                {"Baker":3})
            with path.open(encoding="utf-8-sig",newline="") as file:
                records=list(csv.DictReader(file))
            self.assertEqual(len(records),67)
            baker=next(row for row in records if row["County"]=="Baker")
            self.assertEqual(baker["Discovery status"],"source unavailable")
            self.assertEqual(baker["OSM candidates currently indexed"],"3")
            self.assertEqual(baker["Franchise VF licenses"],"")
            self.assertEqual(baker["Independent VI licenses"],"")
            self.assertIn("not zero",baker["License coverage caveat"])

if __name__=="__main__":
    unittest.main()
