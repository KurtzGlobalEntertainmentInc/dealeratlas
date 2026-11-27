"""Tests for opt-in public inventory watchlists; synthetic data only."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from watch_intelligence import WatchIntelligence


def item(name="demo-1",price=25900,days_ago=0,feed="preowned",status="listed"):
    when=(datetime.now(timezone.utc)-timedelta(days=days_ago)).isoformat()
    return dict(
        feed=feed,id=name,dealer_id="dealer-1",dealership="Demo Dealer",
        year=2024,make="Ford",model="Explorer",trim="XLT",condition="used",
        price=price,vin="1FTFW1E52NFA12345",stock="S101",status=status,
        listing_url="https://demo.invalid/listing",last_seen_utc=when
    )


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.watch=WatchIntelligence(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()

    def test_first_snapshot_sets_baseline_no_old_alert(self):
        wid=self.watch.create_watch("Ford inventory",make="Ford")
        result=self.watch.snapshot([item()])
        self.assertEqual(result["events_added"],0)
        self.assertEqual(len(self.watch.events()),0)
        self.assertEqual(self.watch.summary()["enabled_watches"],1)

    def test_price_reduction_alert_once_with_source(self):
        wid=self.watch.create_watch("Dealer watch",dealer_id="dealer-1")
        initial=item(price=25500,days_ago=2)
        self.watch.snapshot([initial])
        changed=item(price=24500)
        result=self.watch.snapshot([changed])
        self.assertEqual(result["events_added"],1)
        events=self.watch.events()
        self.assertEqual(events[0]["event_kind"],"asking_price_drop")
        self.assertEqual(events[0]["old_price"],25500)
        self.assertEqual(events[0]["new_price"],24500)
        self.assertEqual(events[0]["source_url"],changed["listing_url"])
        self.assertEqual(self.watch.snapshot([changed])["events_added"],0)
        self.assertEqual(self.watch.mark_read(),1)
        self.assertEqual(len(self.watch.events(only_unread=True)),0)

    def test_newly_observed_listing_not_a_completed_sale(self):
        self.watch.create_watch("Used Explorer",make="Ford",model="Explorer")
        self.watch.snapshot([])  # An empty initial watch still establishes a baseline.
        newest=item(name="new-2")
        result=self.watch.snapshot([newest])
        self.assertEqual(result["events_added"],1)
        self.assertEqual(self.watch.events()[0]["event_kind"],"new_listing")
        self.assertEqual(self.watch.snapshot([])["events_added"],0)
        self.assertEqual(len(self.watch.events()),1)
        self.assertNotIn("sold",self.watch.events()[0]["event_kind"])

    def test_uncertain_price_is_not_reported_as_a_discount(self):
        self.watch.create_watch("Invalid prices")
        old=item(price=26000,days_ago=2)
        self.watch.snapshot([old])
        bad=item(price=199,status="price needs verification")
        self.assertEqual(self.watch.snapshot([bad])["events_added"],0)

    def test_condition_max_price_and_enable_toggle(self):
        wid=self.watch.create_watch("Budget used",condition="used",max_price=25000)
        self.watch.snapshot([item(price=26000)])
        self.assertEqual(self.watch.snapshot([item(price=24500)])["events_added"],1)
        self.watch.set_enabled(wid,False)
        self.assertEqual(self.watch.snapshot([item(name="fresh-2")])["events_added"],0)
        self.assertTrue(self.watch.remove_watch(wid))
        self.assertEqual(self.watch.summary()["enabled_watches"],0)

    def test_no_stale_new_listing_notice(self):
        self.watch.create_watch("Inventory",make="Ford")
        self.watch.snapshot([])
        self.assertEqual(self.watch.snapshot([item(name="stale",days_ago=90)])["events_added"],0)

    def test_validations(self):
        with self.assertRaises(ValueError):
            self.watch.create_watch("")
        with self.assertRaises(ValueError):
            self.watch.create_watch("Invalid",condition="wholesale")
        with self.assertRaises(ValueError):
            self.watch.create_watch("Invalid price",max_price=-4)


if __name__=="__main__":
    unittest.main()
