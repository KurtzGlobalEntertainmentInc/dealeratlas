"""Store identity safeguards: a statewide brand name is not a unique address."""
import tempfile
import unittest
from pathlib import Path
from core import Dealer
from database import Repository, dealer_identity, osm_source_ref


def dealer(name, county, city, osm_number, address="", website=""):
    return Dealer(
        name=name, county=county, city=city, website=website,
        address=address,
        source="https://www.openstreetmap.org/node/"+str(osm_number),
    )


class StatewideIdentityTests(unittest.TestCase):
    def test_same_dealer_name_across_counties_is_not_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repository(Path(tmp))
            repo.upsert_dealers([
                dealer("Main Street Autos","Duval","","10"),
                dealer("Main Street Autos","Orange","","11"),
            ])
            all_rows=repo.dealers()
            self.assertEqual(len(all_rows),2)
            self.assertEqual({x.county for x in all_rows},{"Duval","Orange"})
    def test_same_name_same_city_two_osm_locations_remain_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repository(Path(tmp))
            repo.upsert_dealers([
                dealer("Example Motors","Orange","Orlando","20","10 Sample Road"),
                dealer("Example Motors","Orange","Orlando","21","20 Sample Road"),
            ])
            self.assertEqual(len(repo.dealers()),2)
    def test_repeated_same_osm_source_updates_without_duplication(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repository(Path(tmp))
            d=dealer("Sample Automotive","Alachua","","412")
            repo.upsert_dealers([d])
            repo.upsert_dealers([dealer("Sample Automotive","Alachua","","412")])
            self.assertEqual(len(repo.dealers()),1)
    def test_reuse_original_review_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Repository(Path(tmp))
            original=dealer("Retail Auto One","Broward","Fort Lauderdale","45")
            original.review_status="confirmed"
            repo.upsert_dealers([original])
            repo.upsert_dealers([dealer("Retail Auto One","Broward",
                                        "Fort Lauderdale","45")])
            self.assertEqual(repo.dealers()[0].review_status,"confirmed")
    def test_source_id_has_stable_identity_without_site(self):
        a=dealer("Generic Used Cars","Orange","","123")
        b=dealer("Generic Used Cars","Orange","","124")
        self.assertNotEqual(dealer_identity(a),dealer_identity(b))
        self.assertEqual(osm_source_ref(a),"node/123")
if __name__=="__main__":
    unittest.main()
