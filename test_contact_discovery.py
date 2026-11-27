"""Tests for dealership public work-email evidence and safety controls."""
from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from core import Dealer,Employee,normalize_email
from contact_discovery import (
    ContactStore,discover_html_contacts,is_business_email,
    known_name_attachments,name_in_text,role_and_name_from_block
)
from bs4 import BeautifulSoup

def dealer():
    return Dealer("Sample Ford of Orlando",city="Orlando",website="https://sampleford.example/",
                  id="test-dealer-01")

def person(name="Morgan Johnson",email=""):
    return Employee("Sample Ford of Orlando","Orlando",
                    "https://sampleford.example/",name,"Sales Manager",
                    email,"not published","https://sampleford.example/staff",
                    "2026-11-26T10:00:00+00:00",dealer_id="test-dealer-01")

class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=ContactStore(self.temp.name)
        self.d=dealer()
    def tearDown(self):
        self.temp.cleanup()
    def test_reserved_emails_not_admitted(self):
        for x in ("CEO@example.net","staff@example.org","someone@gmail.com","abc@test.com"):
            self.assertFalse(is_business_email(x),x)
    def test_first_party_staff_card(self):
        markup="""<html><div class='staff-card'><h3>Morgan Johnson</h3>
        <p class='job-title'>Sales Manager</p>
        <a href='mailto:morgan.johnson@sampleford.com'>Email Morgan</a></div></html>"""
        people,seen,created=discover_html_contacts(markup,
                     "https://sampleford.example/staff",
                     self.d,[person()],self.store,"first-party")
        self.assertEqual(people,1)
        self.assertEqual(created,1)
        x=self.store.rows()[0]
        self.assertEqual(x["email"],"morgan.johnson@sampleford.com")
        self.assertEqual(x["verification"],"published first-party")
        self.assertGreaterEqual(x["confidence"],90)
        # Dedupe across repeated scans of the same page.
        second=discover_html_contacts(markup,
                     "https://sampleford.example/staff",
                     self.d,[person()],self.store,"first-party")
        self.assertEqual(second[2],0)
    def test_page_footer_not_assigned(self):
        markup="""<h3>Morgan Johnson</h3><p>Sales Manager</p>
        <footer><a href='mailto:contact@sampleford.com'>Contact</a></footer>"""
        discover_html_contacts(markup,"https://sampleford.example/staff",
             self.d,[person()],self.store,"first-party")
        self.assertEqual(self.store.rows(),[])
    def test_single_known_staff_context(self):
        markup="""<p><strong>Morgan Johnson</strong> - Manager
        <a href="mailto:morgan@sampleford.com">Email</a></p>"""
        found=known_name_attachments(BeautifulSoup(markup,"html.parser"),[person()])
        self.assertEqual(len(found),1)
        self.assertEqual(found[0][2],"morgan@sampleford.com")
    def test_printed_email_corrects_malformed_mailto(self):
        markup="""<div class='contact-person'>
        <h3>Morgan Johnson</h3><p>Sales Manager</p>
        <a href='mailto:morgan.johnson@sampleford.comm'>
        morgan.johnson@sampleford.com</a></div>"""
        found=known_name_attachments(BeautifulSoup(markup,"html.parser"),[person()])
        self.assertEqual(len(found),1)
        self.assertEqual(found[0][2],"morgan.johnson@sampleford.com")
        self.assertFalse(is_business_email("morgan.johnson@sampleford.comm"))
    def test_ambiguous_names_rejected(self):
        markup="""<div><p>Morgan Johnson and Jamie Randall</p>
        <a href="mailto:morgan@sampleford.com">Email</a></div>"""
        found=known_name_attachments(BeautifulSoup(markup,"html.parser"),
                                     [person(),person("Jamie Randall")])
        self.assertEqual(found,[])
    def test_external_not_auto_verified(self):
        markup="""<html><h1>Sample Ford of Orlando</h1>
        <div class='staff-card'><h3>Morgan Johnson</h3><p>Sales Manager</p>
        <a href='mailto:morgan@sampleford.com'>Email</a></div></html>"""
        discover_html_contacts(markup,
            "https://directory.example.org/company/sampleford",self.d,
            [person()],self.store,"linked-business-directory")
        self.assertEqual(self.store.rows()[0]["verification"],"needs review")
    def test_evidence_overlay(self):
        self.store.insert(self.d,name="Morgan Johnson",title="Sales Manager",
            email="morgan@sampleford.com",url="https://sampleford.example/staff",
            kind="first-party staff HTML",score=97,
            verification="published first-party")
        members=self.store.enriched_staff([person()])
        self.assertEqual(members[0].email,"morgan@sampleford.com")
        self.assertIn("staff",members[0].source_urls)
    def test_needs_review_not_overlayed(self):
        self.store.insert(self.d,name="Morgan Johnson",title="Sales Manager",
            email="morgan@sampleford.com",url="https://directory.other.com/staff",
            kind="linked-business-directory",score=68,
            verification="needs review")
        members=self.store.enriched_staff([person()])
        self.assertEqual(members[0].email,"")
    def test_review_state_is_preserved_on_refresh(self):
        self.store.insert(self.d,name="Morgan Johnson",title="Sales Manager",
            email="morgan@sampleford.com",url="https://sampleford.example/staff",
            kind="first-party staff HTML",score=97,
            verification="published first-party")
        row=self.store.rows()[0]
        self.store.review(row["id"],"do not contact")
        self.store.insert(self.d,name="Morgan Johnson",title="Sales Manager",
            email="morgan@sampleford.com",url="https://sampleford.example/staff",
            kind="first-party staff HTML",score=97,
            verification="published first-party")
        self.assertEqual(self.store.rows()[0]["verification"],"do not contact")
        self.assertEqual(self.store.enriched_staff([person()])[0].email,"")
    def test_name_block(self):
        self.assertTrue(name_in_text("Morgan Johnson","Manager Morgan Johnson works here."))
        self.assertFalse(name_in_text("Morgan Johnson","Manager Morgan Johnsons works here."))
    def test_role_extraction(self):
        name,title=role_and_name_from_block("General Manager: Morgan Johnson | Email")
        self.assertEqual(name,"Morgan Johnson")
        self.assertEqual(title,"General Manager")

if __name__=="__main__":
    unittest.main()
