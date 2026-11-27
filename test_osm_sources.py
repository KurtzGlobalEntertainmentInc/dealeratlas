"""Overpass source-disposition and county-retry tests; no network."""
from __future__ import annotations
import tempfile
import threading
import unittest
import requests
from pathlib import Path
from unittest.mock import patch
from florida_discovery import CountyProgress, scan
from osm_sources import (
    CountyDiscoveryResult, fetch_county, parse_county_response, ENDPOINTS
)

COUNTY_RESPONSE={
    "elements":[{
        "type":"node","id":1234,"tags":{
            "shop":"car","name":"Example Automotive LLC",
            "addr:city":"Gainesville","addr:street":"Test Drive",
            "addr:housenumber":"17",
            "website":"https://example-auto.invalid"
        }
    }]
}

class Response:
    def __init__(self,status,payload=None,headers=None):
        self.status_code=status
        self.payload=payload
        self.headers=headers or {}
    def json(self):
        return self.payload

class Session:
    def __init__(self,responses):
        self.responses=iter(responses)
        self.requests=[]
    def post(self,endpoint,data=None,timeout=None):
        self.requests.append(endpoint)
        result=next(self.responses)
        if isinstance(result,Exception):
            raise result
        return result

class OverpassSourceTests(unittest.TestCase):
    def fetch(self,session,health=None):
        return fetch_county(
            "Alachua",session,threading.Event(),lambda x:None,
            endpoints=ENDPOINTS,sleep=lambda _:None,health=health)
    def test_documented_fallback_recovers_after_502(self):
        session=Session([
            Response(502),
            Response(200,COUNTY_RESPONSE)
        ])
        result=self.fetch(session)
        self.assertEqual(result.outcome,"completed with candidates")
        self.assertEqual(len(result.dealers),1)
        self.assertEqual(result.attempts,2)
        self.assertEqual(result.endpoint,ENDPOINTS[-1])
        self.assertEqual(result.dealers[0].county,"Alachua")
        self.assertIn("openstreetmap.org/node/1234",result.dealers[0].source)
    def test_provider_cooldown_avoids_repeated_long_timeouts(self):
        health={}
        first=Session([
            Response(503),
            requests.ReadTimeout("Fallback provider did not respond")
        ])
        failed=self.fetch(first,health)
        self.assertEqual(failed.outcome,"source unavailable")
        self.assertEqual(len(health),2)
        second=Session([])
        skipped=self.fetch(second,health)
        self.assertEqual(skipped.attempts,0)
        self.assertEqual(second.requests,[])
        self.assertIn("cooldown",skipped.message)

    def test_valid_zero_is_not_source_unavailable(self):
        result=self.fetch(Session([Response(200,{"elements":[]})]))
        self.assertEqual(result.outcome,"completed empty")
        self.assertEqual(result.dealers,[])
    def test_429_stops_without_switching_provider(self):
        session=Session([
            Response(429,headers={"Retry-After":"120"}),
            Response(200,COUNTY_RESPONSE)
        ])
        result=self.fetch(session)
        self.assertEqual(result.outcome,"rate limited")
        self.assertEqual(result.retry_after_seconds,120)
        self.assertEqual(len(session.requests),1)
    def test_malformed_json_not_reported_as_empty(self):
        result=self.fetch(Session([
            Response(200,{"elements":"oops"}),
            Response(200,{"elements":{}})
        ]))
        self.assertEqual(result.outcome,"source unavailable")
    def test_outside_shop_and_duplicate_node_filtered(self):
        payload={"elements":[COUNTY_RESPONSE["elements"][0],
                             COUNTY_RESPONSE["elements"][0],
                             {"type":"node","id":15,"tags":{
                                 "shop":"bicycle","name":"Not Car Dealer"}}]}
        records=parse_county_response(payload,"Alachua")
        self.assertEqual(len(records),1)
    def test_successful_empty_county_can_be_skipped_and_error_is_retriable(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=CountyProgress(tmp)
            p.write("Baker","completed empty",0,"Valid 200",ENDPOINTS[0],200)
            p.write("Orange","source unavailable",0,"HTTP 502",ENDPOINTS[1],502)
            rows=p.statuses()
            self.assertTrue(rows["Baker"]["last_success_utc"])
            self.assertEqual(rows["Orange"]["last_success_utc"],"")
            self.assertEqual(rows["Baker"]["source_endpoint"],ENDPOINTS[0])
            self.assertEqual(rows["Orange"]["http_status"],502)
    def test_failure_preserves_last_success_and_prior_candidate_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=CountyProgress(tmp)
            p.write("Orange","completed with candidates",3,"OK",ENDPOINTS[0],200)
            original=p.statuses()["Orange"]["last_success_utc"]
            p.write("Orange","source unavailable",0,"HTTP 503",ENDPOINTS[1],503)
            row=p.statuses()["Orange"]
            self.assertEqual(row["candidate_count"],3)
            self.assertEqual(row["last_success_utc"],original)
    def test_scan_keeps_empty_separate_from_502(self):
        with tempfile.TemporaryDirectory() as tmp:
            class FakeSession:
                def __enter__(self):return self
                def __exit__(self,*a):return False
            data={
                "Baker":CountyDiscoveryResult(
                    "completed empty",endpoint=ENDPOINTS[0],http_status=200),
                "Bay":CountyDiscoveryResult(
                    "source unavailable",endpoint=ENDPOINTS[1],http_status=502)
            }
            with patch("florida_discovery.create_session",return_value=FakeSession()):
                result=scan(tmp,["Baker","Bay"],delay=0,recheck_days=0,
                            fetch=lambda county,*a,**kw:data[county])
            self.assertEqual(result["completed_empty"],1)
            self.assertEqual(result["source_unavailable"],1)
            statuses=CountyProgress(tmp).statuses()
            self.assertTrue(statuses["Baker"]["last_success_utc"])
            self.assertEqual(statuses["Bay"]["last_success_utc"],"")
if __name__=="__main__":
    unittest.main()
