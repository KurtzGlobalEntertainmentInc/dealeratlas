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

from core import create_session
from osm_sources import fetch_county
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
                message TEXT DEFAULT '',
                source_endpoint TEXT DEFAULT '',
                http_status INTEGER,
                retry_after_seconds INTEGER DEFAULT 0
              )
            """)
            existing={r["name"] for r in db.execute(
                "PRAGMA table_info(florida_county_discovery)")}
            for name,definition in (
                ("source_endpoint","TEXT DEFAULT ''"),
                ("http_status","INTEGER"),
                ("retry_after_seconds","INTEGER DEFAULT 0"),
            ):
                if name not in existing:
                    db.execute(
                        "ALTER TABLE florida_county_discovery ADD COLUMN "+
                        name+" "+definition)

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

    def write(self,county,status,count,description,endpoint="",http_status=None,retry_after=0):
        with self.connection() as db:
            prior=db.execute(
                "SELECT last_success_utc,candidate_count FROM florida_county_discovery "
                "WHERE county=?",(county,)).fetchone()
            success=status in ("completed with candidates","completed empty",
                               "candidate records found")
            date=now() if success else (
                prior["last_success_utc"] if prior else "")
            saved_count=count if success else (
                prior["candidate_count"] if prior else 0)
            db.execute("""
              INSERT INTO florida_county_discovery(
                county,last_attempt_utc,last_success_utc,candidate_count,status,message,
                source_endpoint,http_status,retry_after_seconds)
              VALUES(?,?,?,?,?,?,?,?,?)
              ON CONFLICT(county) DO UPDATE SET
                last_attempt_utc=excluded.last_attempt_utc,
                last_success_utc=excluded.last_success_utc,
                candidate_count=excluded.candidate_count,
                status=excluded.status,message=excluded.message,
                source_endpoint=excluded.source_endpoint,
                http_status=excluded.http_status,
                retry_after_seconds=excluded.retry_after_seconds
            """,(county,now(),date,saved_count,status,description[:400],
                 endpoint,http_status,retry_after))

    def statuses(self):
        with self.connection() as db:
            return {r["county"]:dict(r) for r in db.execute(
                "SELECT * FROM florida_county_discovery")}

def scan(folder,counties,delay=9.0,recheck_days=14,failed_only=False,fetch=fetch_county):
    folder=Path(folder).expanduser().resolve()
    repo=Repository(folder)
    progress=CountyProgress(folder)
    checked=progress.statuses()
    latest=datetime.now(timezone.utc)-timedelta(days=max(0,recheck_days))
    stop=threading.Event()
    totals={"counties_attempted":0,"new_candidates":0,"counties_with_results":0,
            "completed_empty":0,"source_unavailable":0,"rate_limited":0}
    source_health={}
    with create_session() as session:
        for idx,county in enumerate(counties,1):
            if failed_only and county in checked and checked[county]["status"] in (
                "completed with candidates","completed empty","candidate records found"):
                continue
            if (recheck_days and county in checked and checked[county]["last_success_utc"]
                and not (failed_only and checked[county]["status"] not in (
                    "completed with candidates","completed empty","candidate records found"))):
                observed=datetime.fromisoformat(checked[county]["last_success_utc"])
                if observed>=latest:
                    print(f"[{idx}/{len(counties)}] {county} - recently completed, skipping",
                          flush=True)
                    continue
            print(f"[{idx}/{len(counties)}] {county} County, Florida",flush=True)
            totals["counties_attempted"]+=1
            try:
                result=fetch(county,session,stop,
                    lambda message:print("  "+str(message),flush=True),
                    health=source_health)
                if result.outcome=="completed with candidates":
                    old_count=len(repo.dealers())
                    repo.upsert_dealers(result.dealers)
                    actual_new=max(0,len(repo.dealers())-old_count)
                    totals["new_candidates"]+=actual_new
                    totals["counties_with_results"]+=1
                    print("  {} discovered; {} newly saved dealer records".format(
                        len(result.dealers),actual_new),flush=True)
                elif result.outcome=="completed empty":
                    totals["completed_empty"]+=1
                    print("  Valid OSM query returned zero named car-dealer candidates.",flush=True)
                elif result.outcome=="rate limited":
                    totals["rate_limited"]+=1
                else:
                    totals["source_unavailable"]+=1
                progress.write(
                    county,result.outcome,len(result.dealers),result.message,
                    endpoint=result.endpoint,http_status=result.http_status,
                    retry_after=result.retry_after_seconds)
                if result.outcome=="rate limited":
                    print("  Source rate limited; stopping batch. Retry later.",flush=True)
                    break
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
    p.add_argument("--failed-only",action="store_true",
                   help="Retry only counties with no successful source query")
    args=p.parse_args(argv)
    chosen=[]
    for name in args.county:
        normalized=county_name(name)
        if not normalized:p.error("Unknown Florida county: "+name)
        chosen.append(normalized)
    counties=list(dict.fromkeys(chosen)) if chosen else list(FLORIDA_COUNTIES)
    counties=counties[:max(1,min(67,args.max_counties))]
    scan(args.folder,counties,args.delay,args.recheck_days,args.failed_only)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
