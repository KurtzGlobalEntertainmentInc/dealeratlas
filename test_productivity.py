"""Local research workspace and product UI regression tests."""
from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from core import Dealer, Employee
from workspace_store import WorkspaceStore
from studio_productivity import report_dossier

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)
        self.workspace=WorkspaceStore(self.path)
    def tearDown(self):
        self.tmp.cleanup()
    def test_saved_views_are_reusable_and_deduplicated_by_title(self):
        one=self.workspace.save_view("Ford EV Research",{"type":1,"search":"Lightning"})
        two=self.workspace.save_view("Ford EV Research",{"type":2,"search":"Mustang"})
        self.assertEqual(one,two)
        self.assertEqual(len(self.workspace.views()),1)
        self.assertEqual(self.workspace.views()[0]["filters"]["search"],"Mustang")
        self.assertTrue(self.workspace.delete_view(one))
        self.assertEqual(self.workspace.views(),[])
    def test_notes_local_and_editable(self):
        key=self.workspace.save_note("dealer","dealer-1","Check source")
        second=self.workspace.save_note("dealer","dealer-1","Verified source",key)
        self.assertEqual(key,second)
        self.assertEqual(self.workspace.notes("dealer","dealer-1")[0]["body"],
                         "Verified source")
        self.assertTrue(self.workspace.delete_note(key))
    def test_favorites_and_invalid_notes(self):
        self.workspace.favorite("dealer-1")
        self.assertIn("dealer-1",self.workspace.favorites())
        self.workspace.favorite("dealer-1",False)
        self.assertEqual(self.workspace.favorites(),set())
        with self.assertRaises(ValueError):
            self.workspace.save_note("person","123","Prohibited")
        with self.assertRaises(ValueError):
            self.workspace.save_view("",{})
    def test_dealer_dossier_escapes_content_and_excludes_predictions(self):
        dealer=Dealer(name="<Example> Ford",
                      city="Orlando",website="https://dealer.example",
                      id="dealer-1",county="Orange")
        employee=Employee(
            dealer.name,dealer.city,dealer.website,"Alex Smith",
            "Sales manager","alex@dealer.example","published",
            "https://dealer.example/team",
            "2026-11-26T18:00:00",dealer_id=dealer.id)
        report=report_dossier(self.path,dealer,
            {"phone":"407-555-0101","source_url":"https://dealer.example/contact"},
            [{"dealer_id":dealer.id,"condition":"new"}],[employee],
            {"status":"Reviewed source"})
        content=report.read_text(encoding="utf-8")
        self.assertIn("&lt;Example&gt;",content)
        self.assertIn("alex@dealer.example",content)
        self.assertIn("new vehicle",content.lower())
        self.assertIn("unverified inferred",content.lower())
        self.assertNotIn("inferred@example.com",content)
if __name__=="__main__":
    unittest.main()
