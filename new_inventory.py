#!/usr/bin/env python3
"""Independent publicly advertised NEW vehicle inventory collection.

No DMS/CRM transaction access is implied. MSRP and asking price only when
explicitly published; new stock never enters the used/CPO market pricing pool.
"""
from __future__ import annotations
import argparse
import csv
import fcntl
import hashlib
import re
import sqlite3
import sys
import threading
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urljoin,urlparse
from bs4 import BeautifulSoup

from core import PoliteFetcher,create_session,canonical_site,safe_url,host
from database import Repository
from inventory_store import clean_vin,integer,first_str
from inventory_crawl import extract_new_vehicles,NEW_PATH,tidy

FIELDS=(
  "id","dealer_id","dealership","city","year","make","model","trim",
  "vin","stock","price","msrp","mileage","exterior_color","fuel",
  "transmission","condition","availability","listing_url","image_url",
  "source_type","first_seen_utc","last_seen_utc","last_checked_utc","status"
)
PATHS=(
  "/new-inventory/index.htm","/new-inventory/",
  "/new-vehicles/","/new-cars/","/inventory/new/",
  "/new-inventory.htm","/searchnew.aspx",
  "/new-vehicle-inventory/","/new-inventory/index.htm?start=0"
)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class NewInventoryStore:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True,exist_ok=True)
        self.path=self.folder/"dealership_research.sqlite3"
        self.init()

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=35)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=35000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def init(self):
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS new_inventory_listings (
                id TEXT PRIMARY KEY,
                dealer_id TEXT NOT NULL,
                dealership TEXT NOT NULL,
                city TEXT DEFAULT '',
                year INTEGER,make TEXT DEFAULT '',model TEXT DEFAULT '',
                trim TEXT DEFAULT '',vin TEXT DEFAULT '',stock TEXT DEFAULT '',
                price INTEGER,msrp INTEGER,mileage INTEGER,
                exterior_color TEXT DEFAULT '',fuel TEXT DEFAULT '',
                transmission TEXT DEFAULT '',
                condition TEXT NOT NULL DEFAULT 'new',
                availability TEXT DEFAULT 'unknown',
                listing_url TEXT DEFAULT '',image_url TEXT DEFAULT '',
                source_type TEXT NOT NULL,
                first_seen_utc TEXT NOT NULL,last_seen_utc TEXT NOT NULL,
                last_checked_utc TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'listed'
            );
            CREATE INDEX IF NOT EXISTS idx_new_dealer ON new_inventory_listings(dealer_id);
            CREATE INDEX IF NOT EXISTS idx_new_vin ON new_inventory_listings(vin);
            CREATE INDEX IF NOT EXISTS idx_new_model ON new_inventory_listings(make,model);
            CREATE TABLE IF NOT EXISTS new_inventory_dealer_status(
                dealer_id TEXT PRIMARY KEY,
                dealership TEXT NOT NULL,
                website TEXT NOT NULL,
                last_check_utc TEXT NOT NULL,
                state TEXT NOT NULL,
                pages INTEGER NOT NULL DEFAULT 0,
                listings INTEGER NOT NULL DEFAULT 0,
                message TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS new_inventory_price_history(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_id TEXT NOT NULL, observed_utc TEXT NOT NULL,
                asking_price INTEGER,msrp INTEGER,
                UNIQUE(vehicle_id,observed_utc)
            );
            CREATE INDEX IF NOT EXISTS idx_new_history
                ON new_inventory_price_history(vehicle_id,observed_utc);
            """)

    def ingest(self,dealer,items):
        from inventory_intelligence import InventoryIntelligence
        InventoryIntelligence(self.folder)  # Observation table migration is non-destructive.
        accepted=0
        moment=now()
        with self.connect() as db:
            for source in items:
                if str(source.get("condition","")).lower()!="new":
                    continue
                vin=clean_vin(source.get("vin"))
                stock=first_str(source.get("stock"))[:75]
                link=first_str(source.get("listing_url"))
                key=vin or ("stock:"+stock if stock else "url:"+link)
                if not key or key=="url:" or not link.startswith(("https://","http://")):
                    continue
                carid=hashlib.sha256((dealer.id+"\nnew\n"+key).encode()).hexdigest()[:28]
                year=integer(source.get("year"),1980,datetime.now().year+2)
                make=first_str(source.get("make"))[:75]
                model=first_str(source.get("model"))[:110]
                if not year or not make or not model:
                    continue
                price=integer(source.get("price"),1,10000000)
                msrp=integer(source.get("msrp"),1,10000000)
                # Published prices below $9,000 for new current-model vehicles
                # are often payments/deposits rather than full asking prices.
                if price and price<9000:
                    state="price needs verification"
                else:
                    state="listed"
                availability=first_str(source.get("availability") or "unknown")[:90]
                if "outofstock" in availability.lower():
                    state="unavailable"
                old=db.execute(
                  "SELECT * FROM new_inventory_listings WHERE id=?",(carid,)).fetchone()
                first_seen=old["first_seen_utc"] if old else moment
                row={
                  "id":carid,"dealer_id":dealer.id,"dealership":dealer.name,
                  "city":dealer.city,"year":year,"make":make,"model":model,
                  "trim":first_str(source.get("trim"))[:120],
                  "vin":vin,"stock":stock,"price":price,"msrp":msrp,
                  "mileage":integer(source.get("mileage"),0,2500000),
                  "exterior_color":first_str(source.get("exterior_color"))[:80],
                  "fuel":first_str(source.get("fuel"))[:65],
                  "transmission":first_str(source.get("transmission"))[:85],
                  "condition":"new","availability":availability,
                  "listing_url":link,
                  "image_url":first_str(source.get("image_url"))[:750],
                  "source_type":first_str(source.get("source_type")
                       or "official publicly advertised new inventory")[:110],
                  "first_seen_utc":first_seen,
                  "last_seen_utc":moment,"last_checked_utc":moment,
                  "status":state,
                }
                if old:
                    for field in ("price","msrp","mileage","vin","stock",
                                  "trim","image_url","exterior_color","fuel",
                                  "transmission"):
                        if row[field] in ("",None):
                            row[field]=old[field]
                keys=",".join(FIELDS)
                placeholders=",".join("?" for _ in FIELDS)
                changes=",".join(x+"=excluded."+x for x in FIELDS
                                  if x not in ("id","first_seen_utc"))
                db.execute(
                   f"INSERT INTO new_inventory_listings({keys}) VALUES({placeholders}) "
                   f"ON CONFLICT(id) DO UPDATE SET {changes}",
                   [row[k] for k in FIELDS])
                if price is not None:
                    db.execute("""INSERT OR IGNORE INTO new_inventory_price_history
                        (vehicle_id,observed_utc,asking_price,msrp)
                        VALUES(?,?,?,?)""",(carid,moment,price,msrp))
                InventoryIntelligence.append_observation(db,row,"new")
                accepted+=1
        return accepted

    def record(self,dealer,state,pages,listings,message=""):
        with self.connect() as db:
            db.execute("""
            INSERT INTO new_inventory_dealer_status(
                dealer_id,dealership,website,last_check_utc,state,pages,listings,message)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(dealer_id) DO UPDATE SET
              dealership=excluded.dealership,website=excluded.website,
              last_check_utc=excluded.last_check_utc,state=excluded.state,
              pages=excluded.pages,listings=excluded.listings,message=excluded.message
            """,(dealer.id,dealer.name,dealer.website,now(),state,pages,listings,message[:450]))

    def scan_status(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM new_inventory_dealer_status ORDER BY last_check_utc DESC")]

    def listings(self,limit=50000):
        with self.connect() as db:
            result=[dict(row) for row in db.execute(
                "SELECT * FROM new_inventory_listings ORDER BY last_seen_utc DESC,price "
                "LIMIT ?",(min(limit,50000),))]
        stale=datetime.now(timezone.utc)-timedelta(hours=48)
        for row in result:
            row.update({
                "deal_rating":"Not rated — new inventory",
                "market_estimate":None,"gap_pct":None,"confidence":"Not applicable",
                "comp_count":0,"comp_dealers":0,
                "market_reason":"New vehicle prices are not mixed with used/CPO peer comparisons",
            })
            try:
                if (datetime.fromisoformat(row["last_seen_utc"])<stale
                        and row["status"]=="listed"):
                    row["status"]="not recently reconfirmed"
            except (ValueError,TypeError):
                pass
        return result

    def count(self):
        with self.connect() as db:
            row=db.execute("""
            SELECT COUNT(*) AS total,COUNT(DISTINCT dealer_id) AS dealerships,
                   SUM(CASE WHEN price IS NOT NULL THEN 1 ELSE 0 END) AS with_price
            FROM new_inventory_listings""").fetchone()
        return dict(row)

    def export(self):
        path=self.folder/"new_vehicles.csv"
        rows=self.listings(50000)
        with path.open("w",newline="",encoding="utf-8-sig") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else FIELDS)
            writer.writeheader()
            if rows:writer.writerows(rows)
        return path


def new_inventory_links(page,url,site):
    soup=BeautifulSoup(page,"html.parser")
    scored={}
    for a in soup.select("a[href]")[:14000]:
        dest=safe_url(a.get("href",""),site)
        if not dest:
            continue
        path=urlparse(dest).path.casefold()
        if (any(k in path for k in
                ("/used", "/preowned", "/pre-owned", "/certified",
                 "/privacy", "/terms", "/finance", "/service", "/parts"))):
            continue
        label=tidy(a.get_text(" ",strip=True)).casefold()[:150]
        if not NEW_PATH.search(path):
            continue
        score=10
        if any(s in label for s in ("new inventory","new vehicles",
                                    "shop new","new cars")):
            score+=8
        if any(s in path for s in ("detail","vdp","vehicle")):
            score+=4
        scored[dest]=max(score,scored.get(dest,0))
    return sorted(scored,key=lambda x:(-scored[x],x))[:120]


def crawl_dealer(dealer,fetcher,store,page_limit):
    site=canonical_site(dealer.website)
    if not site:
        store.record(dealer,"invalid website",0,0)
        return 0,0
    queue=[site]+[urljoin(site,x.lstrip("/")) for x in PATHS]
    visited=set()
    found={}
    pages=0
    while queue and pages<page_limit and not fetcher.stop.is_set():
        url=safe_url(queue.pop(0),site)
        if not url or url in visited:
            continue
        visited.add(url)
        response=fetcher.get(url,site)
        if not response:
            continue
        final,body=response
        if not body or len(body)>2_000_000:
            continue
        page=body.decode("utf-8",errors="replace")
        try:
            items=extract_new_vehicles(page,final,site)
            for item in items:
                key=item.get("vin") or item.get("stock") or item.get("listing_url")
                if key:
                    found[key]=item
            pages+=1
            for nxt in new_inventory_links(page,final,site)[:55]:
                if nxt not in visited and nxt not in queue:
                    queue.append(nxt)
        except Exception as exc:
            print("  Parse failure",str(exc)[:150],flush=True)
    count=store.ingest(dealer,found.values()) if found else 0
    state=("indexed advertised new vehicles" if count else
           "accessible, no confirmed new vehicle records" if pages else
           "blocked or inaccessible")
    store.record(dealer,state,pages,count,
                 "New inventory sources; full VIN/stock records only. No sold units inferred.")
    return pages,count


def main(argv=None):
    ap=argparse.ArgumentParser(description="Robots-aware public NEW automobile inventory collector")
    ap.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    ap.add_argument("--limit",type=int,default=0)
    ap.add_argument("--dealer-id",action="append",default=[])
    ap.add_argument("--pages-per-dealer",type=int,default=12)
    ap.add_argument("--delay",type=float,default=3)
    ap.add_argument("--skip-recent-hours",type=int,default=8)
    args=ap.parse_args(argv)
    if not (1<=args.pages_per_dealer<=80 and 2<=args.delay<=90):
        ap.error("pages-per-dealer 1-80; delay 2-90 seconds")
    store=NewInventoryStore(args.folder)
    # Prevent concurrent full/new inventory jobs from overlapping when the
    # scheduled service and manual research trigger at nearly the same time.
    run_lock=(store.folder/"new_inventory_crawl.lock").open("a+")
    try:
        fcntl.flock(run_lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        run_lock.close()
        print("New vehicle inventory research is already running.",flush=True)
        return 0
    repo=Repository(Path(args.folder))
    dealers=[d for d in repo.dealers() if d.website and not d.exclude
             and d.discovery_status!="excluded: not new-car"]
    if args.dealer_id:
        chosen=set(args.dealer_id)
        dealers=[d for d in dealers if d.id in chosen]
    else:
        franchise={
            "confirmed new-car dealer","confirmed by supplied seed",
            "franchised-brand candidate: verify",
            "search-index franchise candidate: verify",
            "new inventory linked on website: verify",
        }
        dealers=[d for d in dealers if
                 d.review_status=="confirmed new-car" or d.discovery_status in franchise]
    if args.skip_recent_hours:
        checks={x["dealer_id"]:x for x in store.scan_status()}
        since=datetime.now(timezone.utc)-timedelta(hours=args.skip_recent_hours)
        dealers=[d for d in dealers if
                 d.id not in checks or
                 datetime.fromisoformat(checks[d.id]["last_check_utc"])<since]
    if args.limit:
        dealers=dealers[:args.limit]
    print(f"NEW vehicle inventory discovery: {len(dealers)} dealerships",flush=True)
    count=0
    with create_session() as session:
        fetcher=PoliteFetcher(session,threading.Event(),args.delay,
                              lambda message:print("  "+str(message),flush=True))
        for index,dealer in enumerate(dealers,1):
            print(f"[{index}/{len(dealers)}] {dealer.name} | {dealer.website}",flush=True)
            try:
                pages,added=crawl_dealer(dealer,fetcher,store,args.pages_per_dealer)
                count+=added
                print(f"  {pages} pages; {added} new cars indexed",flush=True)
            except KeyboardInterrupt:
                print("Interrupted; completed dealer results saved",flush=True)
                return 130
            except Exception as exc:
                store.record(dealer,"error",0,0,str(exc))
                print("  ERROR:",str(exc)[:160],flush=True)
            if index%10==0:
                store.export()
    store.export()
    print("COMPLETE new vehicles:",store.count(),"pass records:",count,flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
