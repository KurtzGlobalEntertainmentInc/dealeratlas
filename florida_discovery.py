#!/usr/bin/env python3
"""Resumable OpenStreetMap car-dealer discovery across Florida's 67 counties.

OSM data is a public discovery candidate list, NOT a dealer-license registry.
Each county is checked individually. Respect API status responses and pacing.
"""
from __future__ import annotations
import argparse
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import Dealer, create_session, discover_osm
from database import Repository
from florida_statewide import FLORIDA_COUNTIES, county_name

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

class CountyProgress:
    def __init__(self,folder):
        self.path=Path(folder).expanduser().resolve()/"dealership_research.sqlite3"
        with self.connection() as db:
            db.execute("""
              CREATE TABLE IF NOT EXISTS florida_county_discovery(
                county TEXT PRIMARY KEY,
                last_attempt_utc TEXT NOT NULL,
                last_success_utc TEXT DEFAULT '',
                candidate_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'not started',
                message TEXT DEFAULT ''
              )
            """)

    def connection(self):
        import contextlib
        @contextlib.contextmanager
        def connect():
            db=sqlite3.connect(self.path,timeout=30)
            db.row_factory=sqlite3.Row
            try:
                yield db
                db.commit()
            finally: db.close()
        return connect()

    def write(self,county,status,count,description):
        with self.connection() as db:
            prior=db.execute(
                "SELECT last_success_utc,candidate_count FROM florida_county_discovery "
                "WHERE county=?",(county,)).fetchone()
            success=(status=="candidate records found")
            date=now() if success else (
                prior["last_success_utc"] if prior else "")
            saved_count=count if success else (
                prior["candidate_count"] if prior else 0)
            db.execute("""
              INSERT INTO florida_county_discovery(
                county,last_attempt_utc,last_success_utc,candidate_count,status,message)
              VALUES(?,?,?,?,?,?)
              ON CONFLICT(county) DO UPDATE SET
                last_attempt_utc=excluded.last_attempt_utc,
                last_success_utc=excluded.last_success_utc,
                candidate_count=excluded.candidate_count,
                status=excluded.status,message=excluded.message
            """,(county,now(),date,saved_count,status,description[:400]))

    def statuses(self):
        with self.connection() as db:
            return {r["county"]:dict(r) for r in db.execute(
                "SELECT * FROM florida_county_discovery")}

def scan(folder,counties,delay=9.0,recheck_days=14):
    folder=Path(folder).expanduser().resolve()
    repo=Repository(folder)
    progress=CountyProgress(folder)
    checked=progress.statuses()
    latest=datetime.now(timezone.utc)-timedelta(days=max(0,recheck_days))
    stop=threading.Event()
    totals={"counties_attempted":0,"new_candidates":0,"counties_with_results":0,
            "unavailable_or_empty":0}
    with create_session() as session:
        for idx,county in enumerate(counties,1):
            if recheck_days and county in checked and checked[county]["last_success_utc"]:
                observed=datetime.fromisoformat(checked[county]["last_success_utc"])
                if observed>=latest:
                    print(f"[{idx}/{len(counties)}] {county} - recently completed, skipping",
                          flush=True)
                    continue
            print(f"[{idx}/{len(counties)}] {county} County, Florida",flush=True)
            totals["counties_attempted"]+=1
            try:
                candidates=discover_osm(
                    [county],session,stop,lambda message:print("  "+str(message),flush=True))
                if candidates:
                    for dealer in candidates:
                        dealer.county=county
                        dealer.notes=("County from OSM administrative boundary; "
                                      "dealer license unverified. "+(dealer.notes or ""))
                    inserted=repo.upsert_dealers(candidates)
                    progress.write(county,"candidate records found",len(candidates),
                                   "OpenStreetMap boundary search; license status unverified")
                    totals["new_candidates"]+=inserted
                    totals["counties_with_results"]+=1
                    print(f"  {inserted} source-backed candidate entries saved",flush=True)
                else:
                    progress.write(county,"no data or source unavailable",0,
                        "No results; may be incomplete, blocked, or rate-limited")
                    totals["unavailable_or_empty"]+=1
            except KeyboardInterrupt:
                print("Interrupted; saved county records retained.",flush=True)
                break
            except Exception as exc:
                progress.write(county,"source error",0,str(exc))
                print("  Source error:",str(exc)[:200],flush=True)
            if idx<len(counties):
                time.sleep(max(2.5,delay))
    print("FLORIDA STATEWIDE DISCOVERY STATUS:",totals,flush=True)
    return totals

def main(argv=None):
    p=argparse.ArgumentParser(description="Resumable 67-county Florida car-dealership discovery")
    p.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    p.add_argument("--county",action="append",default=[],
                   help="Restrict to one or more counties; repeat flag")
    p.add_argument("--max-counties",type=int,default=67)
    p.add_argument("--delay",type=float,default=9)
    p.add_argument("--recheck-days",type=int,default=14)
    args=p.parse_args(argv)
    chosen=[]
    for name in args.county:
        normalized=county_name(name)
        if not normalized:p.error("Unknown Florida county: "+name)
        chosen.append(normalized)
    counties=list(dict.fromkeys(chosen)) if chosen else list(FLORIDA_COUNTIES)
    counties=counties[:max(1,min(67,args.max_counties))]
    scan(args.folder,counties,args.delay,args.recheck_days)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
