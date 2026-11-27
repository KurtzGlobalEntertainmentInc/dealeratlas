"""Email pattern inference: predictions are never verified contact records."""
from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path
from core import Dealer,Employee
from email_inference import infer_for_dealer,local_for,EmailInference


def staff(dealer,name,email="",review="unreviewed"):
    return Employee(
        dealer.name,dealer.city,dealer.website,
        name,"Sales Consultant",email,
        "public direct email" if email else "not published",
        dealer.website+"staff",
        datetime.now(timezone.utc).isoformat(),
        dealer_id=dealer.id,review_status=review
    )


class TestEmailInference(unittest.TestCase):
    def setUp(self):
        self.dealer=Dealer("Sample Ford",website="https://sampleford.com",
                           city="Orlando",id="store1")

    def test_pattern_examples(self):
        self.assertEqual(local_for("John Smith","first.last"),"john.smith")
        self.assertEqual(local_for("John Smith","flast"),"jsmith")
        self.assertEqual(local_for("John Smith","firstl"),"johns")

    def test_single_public_example_low_confidence(self):
        people=[staff(self.dealer,"Alex Parker","aparker@sampleford.com"),
                staff(self.dealer,"Morgan Johnson")]
        candidates=infer_for_dealer(self.dealer,people)
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]["email"],"mjohnson@sampleford.com")
        self.assertEqual(candidates[0]["confidence_label"],"Low")
        self.assertEqual(candidates[0]["support"],1)
        self.assertIn("NOT VERIFIED",candidates[0]["status"])

    def test_multiple_matching_examples_increase_support(self):
        known=[("Alex Parker","aparker@sampleford.com"),
               ("Kara Lucas","klucas@sampleford.com"),
               ("David Brown","dbrown@sampleford.com"),
               ("Morgan Hicks","mhicks@sampleford.com")]
        people=[staff(self.dealer,n,e) for n,e in known]
        people.append(staff(self.dealer,"Sam Reeves"))
        candidates=infer_for_dealer(self.dealer,people)
        self.assertEqual(len(candidates),1)
        self.assertEqual(candidates[0]["email"],"sreeves@sampleford.com")
        self.assertEqual(candidates[0]["support"],4)
        self.assertEqual(candidates[0]["confidence_label"],"High")

    def test_ambiguous_first_name_email_collision(self):
        employees=[
            staff(self.dealer,"Alex Parker","alex@sampleford.com"),
            staff(self.dealer,"Morgan Johnson"),
            staff(self.dealer,"Morgan Blake"),
        ]
        candidates=infer_for_dealer(self.dealer,employees)
        self.assertFalse(any(x["email"]=="morgan@sampleford.com"
                             for x in candidates))
    def test_do_not_infer_suppressed(self):
        people=[staff(self.dealer,"Alex Parker","aparker@sampleford.com"),
                staff(self.dealer,"Morgan Johnson")]
        candidates=infer_for_dealer(self.dealer,people,["mjohnson@sampleford.com"])
        self.assertEqual(candidates,[])

    def test_never_cross_dealership_boundaries(self):
        other=Dealer("Sample Toyota",website="https://sampletoyota.com",
                     city="Orlando",id="store2")
        people=[staff(other,"Alex Parker","aparker@sampleford.com"),
                staff(self.dealer,"Morgan Johnson")]
        self.assertEqual(infer_for_dealer(self.dealer,people),[])

    def test_reviewed_incorrect_not_a_donor(self):
        people=[staff(self.dealer,"Alex Parker","aparker@sampleford.com","incorrect"),
                staff(self.dealer,"Morgan Johnson")]
        self.assertEqual(infer_for_dealer(self.dealer,people),[])

    def test_free_mail_is_never_source_domain(self):
        people=[staff(self.dealer,"Alex Parker","aparker@gmail.com"),
                staff(self.dealer,"Morgan Johnson")]
        self.assertEqual(infer_for_dealer(self.dealer,people),[])

    def test_no_prediction_for_person_with_email(self):
        people=[staff(self.dealer,"Alex Parker","aparker@sampleford.com"),
                staff(self.dealer,"Morgan Johnson","mjohnson@sampleford.com")]
        self.assertEqual(infer_for_dealer(self.dealer,people),[])


if __name__=="__main__":
    unittest.main()
