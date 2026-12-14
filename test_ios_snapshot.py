import json
import unittest
from unittest.mock import patch
from export_ios_snapshot import export

class SnapshotTests(unittest.TestCase):
    @patch("export_ios_snapshot.ResearchAPI")
    def test_allowlist_and_deduplication(self, api):
        def route(path):
            if path.startswith("/v1/dealers"):
                row = {"id": 1, "name": "Example Motors", "email": "private@example.invalid", "notes": "private"}
                return {"items": [row, row]}
            row = {"id": 2, "year": "2026", "price": "25000", "make": "Example", "vin": "private", "customer": "private"}
            return {"items": [row, row]}
        api.return_value.route.side_effect = route
        snapshot = export(".")
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertEqual(len(snapshot["dealers"]), 1)
        self.assertEqual(len(snapshot["inventory"]), 1)
        self.assertEqual(snapshot["inventory"][0]["price"], 25000)
        self.assertNotIn("private", json.dumps(snapshot))

    @patch("export_ios_snapshot.ResearchAPI")
    def test_invalid_numeric_data(self, api):
        api.return_value.route.side_effect = lambda p: {"items": [] if "dealers" in p else [{"id":"a","price":"nan","year":"unknown"}]}
        snapshot = export(".")
        self.assertIsNone(snapshot["inventory"][0]["price"])
        self.assertIsNone(snapshot["inventory"][0]["year"])
        json.dumps(snapshot, allow_nan=False)
