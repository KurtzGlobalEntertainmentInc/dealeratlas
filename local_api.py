"""Opt-in, loopback-only read API for public Dealer Atlas research data.

Requires a random per-run bearer token. Never serves staff emails, private notes,
credentials, inferred contacts, authorizations, or the raw research database.
"""
from __future__ import annotations
import argparse
import json
import secrets
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs,urlsplit

from database import Repository
from florida_statewide import FloridaRegistry
from watch_intelligence import WatchIntelligence


def bounded_int(value,default=50,maximum=100):
    try:return max(1,min(maximum,int(value)))
    except (ValueError,TypeError):return default


class ResearchAPI:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
    def route(self,raw_path):
        url=urlsplit(raw_path)
        args=parse_qs(url.query)
        limit=bounded_int(args.get("limit",[50])[0])
        if url.path=="/v1/health":
            return {"status":"ok","data_scope":"public-research-only",
                    "warning":"Not verified dealership status or actual sales."}
        if url.path=="/v1/dealers":
            q=args.get("q",[""])[0].strip().casefold()[:80]
            county=args.get("county",[""])[0].strip().casefold()[:80]
            dealers=[]
            for dealer in Repository(self.folder).dealers():
                if dealer.exclude:continue
                if county and dealer.county.casefold()!=county:continue
                if q and q not in (dealer.name+" "+dealer.city+" "+dealer.brand).casefold():
                    continue
                dealers.append({
                    "id":dealer.id,"name":dealer.name,"city":dealer.city,
                    "county":dealer.county,"brand":dealer.brand,
                    "website":dealer.website,"public_source":dealer.source,
                    "review_status":dealer.review_status,
                    "licensing_verified":False
                })
                if len(dealers)>=limit:break
            return {"items":dealers,"limit":limit,
                    "notice":"Directory entries can be unlicensed candidates."}
        if url.path=="/v1/inventory":
            condition=args.get("condition",[""])[0].lower()
            if condition not in ("","new","used","certified"):
                return {"error":"Invalid condition."}
            make=args.get("make",[""])[0].strip().casefold()[:80]
            dealer=args.get("dealer_id",[""])[0].strip()[:120]
            items=[]
            for row in WatchIntelligence(self.folder).load_inventory():
                if condition and row.get("condition")!=condition:continue
                if make and str(row.get("make") or "").casefold()!=make:continue
                if dealer and row.get("dealer_id")!=dealer:continue
                items.append({key:row.get(key) for key in (
                    "id","dealer_id","dealership","make","model","year",
                    "condition","price","vin","stock","listing_url",
                    "last_seen_utc","status")})
                if len(items)>=limit:break
            return {"items":items,"limit":limit,
                    "notice":"Advertised listings only, not confirmed available stock."}
        if url.path=="/v1/counties":
            return {"items":FloridaRegistry(self.folder).county_coverage(),
                    "warning":"Empty source records are not zero licensed dealers."}
        if url.path=="/v1/watch-events":
            # Watchlist activity contains only public listing sources, no notes.
            return {"items":[{k:e.get(k) for k in (
                "watch_title","event_kind","dealership","vehicle",
                "old_price","new_price","observed_utc","source_url")}
                for e in WatchIntelligence(self.folder).events(limit=limit)]}
        raise LookupError("Unknown read-only endpoint.")


def create_handler(api,token):
    class Handler(BaseHTTPRequestHandler):
        server_version="DealerAtlasLocalAPI/1.0"
        def do_GET(self):
            authorized=secrets.compare_digest(
                self.headers.get("Authorization",""),
                "Bearer "+token)
            if not authorized:
                return self.respond(401,{"error":"Bearer authentication required."})
            try:
                answer=api.route(self.path)
                self.respond(400 if "error" in answer else 200,answer)
            except LookupError:
                self.respond(404,{"error":"Endpoint not found."})
            except (ValueError,TypeError):
                self.respond(400,{"error":"Invalid request."})
            except Exception:
                self.respond(500,{"error":"Local database unavailable."})
        def do_POST(self):
            self.respond(405,{"error":"API is read-only."})
        def respond(self,status,body):
            data=json.dumps(body,ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            self.wfile.write(data)
        def log_message(self,*args):
            pass  # Avoid accidentally logging bearer tokens or request parameters.
    return Handler


def main(argv=None):
    parser=argparse.ArgumentParser(description="Opt-in, localhost-only research API")
    parser.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    parser.add_argument("--port",type=int,default=8777)
    args=parser.parse_args(argv)
    if not 1024<=args.port<=65535:
        parser.error("Port must be 1024–65535.")
    token=secrets.token_urlsafe(32)
    api=ResearchAPI(args.folder)
    server=ThreadingHTTPServer(("127.0.0.1",args.port),create_handler(api,token))
    print("Local API: http://127.0.0.1:{}/v1/health".format(args.port),flush=True)
    print("Session API key: "+token,flush=True)
    print("Header: Authorization: Bearer [session API key]",flush=True)
    print("Read-only; no public-network binding or accounts.",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return 0


if __name__=="__main__":
    raise SystemExit(main())
