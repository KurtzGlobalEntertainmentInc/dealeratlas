"""Florida state-market peer-comparison guard tests."""
from datetime import datetime, timezone
import unittest
from market_pricing import evaluate_one
from test_pricing_guards import row

class StatewideMarketTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.target=row("target","store-0",price=25000,trim="XLE")
        self.target["market_area"]="Southeast Florida"
    def test_excludes_other_fl_market_regions(self):
        distant=[row(i,"other-"+str(i),price=26000+i*50,trim="XLE")
                 for i in range(12)]
        for x in distant:x["market_area"]="Northwest Florida"
        result=evaluate_one(self.target,distant,self.now)
        self.assertEqual(result["deal_rating"],"Not rated")
        self.assertIn("same broad Florida market",result["reason"])
    def test_uses_same_market_with_independent_dealers(self):
        nearby=[row(i,"near-"+str(i),price=26000+i*50,trim="XLE")
                for i in range(12)]
        for x in nearby:x["market_area"]="Southeast Florida"
        result=evaluate_one(self.target,nearby,self.now)
        self.assertGreaterEqual(result["comp_count"],4)
        self.assertIsNotNone(result["market_estimate"])
        self.assertIn("Southeast Florida",result["reason"])
    def test_unattributed_location_caps_confidence(self):
        self.target["market_area"]=""
        candidates=[row(i,"dealer-"+str(i),price=26000+i*50,trim="XLE")
                    for i in range(12)]
        result=evaluate_one(self.target,candidates,self.now)
        self.assertEqual(result["confidence"],"Low")
        self.assertIn("indicative only",result["reason"])
if __name__=="__main__":
    unittest.main()
