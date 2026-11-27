#!/usr/bin/env python3
"""Scheduled and manual used-inventory refresh service for Dealer Atlas.

Single-run flock prevents overlapping crawls. Manual override requested during a
running scan sets a durable flag; that scan performs one additional pass.
launchd invokes this service 08:00 / 14:00 / 20:00 Mac local time.
"""
import argparse
import fcntl
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(os.environ.get("DEALER_ATLAS_DATA_DIR",str(Path.home()/"Documents"/"CentralFLDealerResearch")))
HERE=Path(__file__).resolve().parent
LOCK=ROOT/"inventory_service.lock"
STATE=ROOT/"inventory_feed_state.json"
REQUEST=ROOT/"inventory_manual_request.json"
LOG=ROOT/"inventory_service.log"
MAX_QUEUED_PASSES=1

def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def report(state, **updates):
    state.update(updates)
    state["updated_utc"]=utc()
    temp=STATE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state,indent=2))
    temp.replace(STATE)

def logging(message):
    line=f"[{utc()}] {message}"
    print(line,flush=True)

def queue_manual():
    tmp=REQUEST.with_suffix(".tmp")
    tmp.write_text(json.dumps({"requested_utc":utc(),"status":"queued"}))
    tmp.replace(REQUEST)
    logging("Manual refresh queued; active service will run again when current pass finishes.")

def one_pass(state, kind):
    report(state,status="running",run_kind=kind,last_started_utc=utc(),phase="collecting inventory")
    python=str(HERE/".venv"/"bin"/"python")
    if not Path(python).exists():
        python=sys.executable
    portable=os.environ.get("DEALER_ATLAS_FROZEN_EXECUTABLE","")
    command=([portable,"--worker","inventory_crawl"] if portable else
             [python,"-u",str(HERE/"inventory_crawl.py")])
    command+=["--folder",str(ROOT),"--pages-per-dealer","15",
             "--delay","3","--skip-recent-hours","0"]
    logging(kind+" public inventory refresh started.")
    proc=subprocess.run(command,cwd=HERE,stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,text=True,errors="replace")
    output=proc.stdout or ""
    with LOG.open("a",encoding="utf-8") as f:
        f.write("\n[CRAWLER "+kind+"]\n"+output[-250000:]+"\n")
    for line in output.splitlines()[-7:]:
        logging("  "+line)
    # Separate new-stock crawl; never place new-car advertisements in the
    # used-vehicle valuation population.
    report(state,phase="collecting published new vehicle inventory")
    new_command=([portable,"--worker","new_inventory"] if portable else
                 [python,"-u",str(HERE/"new_inventory.py")])
    new_command+=["--folder",str(ROOT),"--pages-per-dealer","12",
                 "--delay","3","--skip-recent-hours","0"]
    new_proc=subprocess.run(new_command,cwd=HERE,stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,text=True,errors="replace")
    new_output=new_proc.stdout or ""
    with LOG.open("a",encoding="utf-8") as f:
        f.write("\n[NEW VEHICLE CRAWLER "+kind+"]\n"+
                new_output[-250000:]+"\n")
    for line in new_output.splitlines()[-7:]:
        logging("  [NEW] "+line)
    if new_proc.returncode!=0:
        logging("New inventory crawler returned "+str(new_proc.returncode))
    if proc.returncode!=0:
        logging("Crawl finished with code "+str(proc.returncode))
        report(state,status="partial",phase="crawl incomplete",
               last_error=f"Crawler exit {proc.returncode}")
        return False
    report(state,phase="evaluating market comparisons")
    try:
        from market_pricing import MarketEngine
        from inventory_store import InventoryStore
        from new_inventory import NewInventoryStore
        from inventory_intelligence import InventoryIntelligence
        from pricing_validation import validate
        market=MarketEngine(ROOT)
        market.record_observations()
        result=market.evaluate_all()
        InventoryStore(ROOT).export()
        new_store=NewInventoryStore(ROOT)
        new_store.export()
        new_count=new_store.count()["total"]
        logging("Market results: "+str(result))
        logging("New inventory saved: "+str(new_count))
        research=InventoryIntelligence(ROOT)
        research.migrate_price_only_history()
        quality=research.evaluate_dealers()
        research.export_report()
        research.export_vin_overlap_report()
        checks=research.summary()
        benchmark=validate(ROOT,limit=850)
        if new_proc.returncode==0:
            try:
                from watch_intelligence import WatchIntelligence
                watched=WatchIntelligence(ROOT).snapshot()
                logging("Watchlist changes: "+str(watched["events_added"])+
                        " new source observations")
            except Exception as watch_error:
                logging("Watchlist source reconciliation incomplete: "+str(watch_error))
        logging("Dealer source audit: "+str(quality["statuses"]))
        logging("VIN coverage: "+str(checks["vin_coverage_pct"])+"% ; "
                "asking-price validation median error: "+
                str(benchmark["median_absolute_pct_error_all"])+"%")
        report(state,status="complete" if new_proc.returncode==0 else "partial",
               phase="ready",last_success_utc=utc(),
               last_error="" if new_proc.returncode==0 else "New inventory refresh incomplete",
               vehicles=result["vehicles"],new_vehicles=new_count,
               rated=result["rated"],confidence_high=result["high_confidence"])
        return new_proc.returncode==0
    except Exception as error:
        logging("Market evaluation error: "+str(error))
        report(state,status="partial",phase="valuation failed",
               last_error=str(error))
        return False

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--mode",choices=("scheduled","manual"),default="scheduled")
    options=ap.parse_args()
    ROOT.mkdir(parents=True,exist_ok=True)
    with LOCK.open("a+") as handle:
        try:
            fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            if options.mode=="manual":
                queue_manual()
                return 0
            logging("Scheduled pass skipped because another refresh is active.")
            return 0
        state={}
        if STATE.exists():
            try:state=json.loads(STATE.read_text())
            except (ValueError,OSError):pass
        # Preserve manual request timestamp and run a fresh pass when one is queued.
        if REQUEST.exists():
            REQUEST.unlink(missing_ok=True)
        try:
            success=one_pass(state,options.mode)
            if REQUEST.exists():
                REQUEST.unlink(missing_ok=True)
                logging("Running queued manual override after active refresh.")
                success=one_pass(state,"queued manual") and success
            return 0 if success else 2
        except Exception as exc:
            logging("Service error: "+repr(exc)+"\n"+traceback.format_exc())
            report(state,status="error",phase="service failed",last_error=str(exc))
            return 1

if __name__=="__main__":
    raise SystemExit(main())
