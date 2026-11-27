"""Transparency report for the used/CPO regional asking-price comparison model.

This is an out-of-dealership peer ASKING PRICE check, not a backtest against
actual market transaction data or proven valuation accuracy. No fitted
parameters are learned from holdout records. Source data may be stale or
incomplete, and trim/equipment detail is sometimes absent.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import statistics
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path

from market_pricing import evaluate_one,segment,valid,VERSION

UTC=timezone.utc


def median(values):
    return round(statistics.median(values),2) if values else None


def validate(folder,limit=850):
    folder=Path(folder).expanduser().resolve()
    db=sqlite3.connect(folder/"dealership_research.sqlite3",timeout=35)
    db.row_factory=sqlite3.Row
    rows=[dict(r) for r in db.execute(
        "SELECT * FROM inventory_listings ORDER BY id")]
    db.close()
    from database import Repository
    from florida_statewide import COUNTY_MARKET
    counties={dealer.id:dealer.county for dealer in Repository(folder).dealers()}
    for row in rows:
        row["market_area"]=COUNTY_MARKET.get(counties.get(row["dealer_id"],""),"")
    when=datetime.now(UTC)
    eligible=[r for r in rows if valid(r,when)]
    by_segment=defaultdict(list)
    for r in eligible:
        by_segment[segment(r)].append(r)
    # Deterministic sampling, independent of database insertion order.
    targets=sorted(eligible,key=lambda r:hashlib.sha256(
        r["id"].encode()).digest())[:min(len(eligible),limit)]
    errors=[]
    baseline=[]
    confidence=Counter()
    reasons=Counter()
    for row in targets:
        pool=by_segment[segment(row)]
        result=evaluate_one(row,pool,when)
        confidence[result["confidence"]]+=1
        if result["market_estimate"] is None:
            reasons[result["reason"]]+=1
            continue
        actual=row["price"]
        estimate=result["market_estimate"]
        if not actual or actual<1:
            continue
        ape=abs(estimate-actual)/actual*100
        signed=(estimate-actual)/actual*100
        errors.append({
           "absolute_error_pct":ape,"signed_error_pct":signed,
           "confidence":result["confidence"],
           "dealer_id":row["dealer_id"],"segment":" ".join(segment(row)),
        })
        candidates=[x["price"] for x in pool if x["dealer_id"]!=row["dealer_id"]
                    and (not row["vin"] or x.get("vin")!=row["vin"])
                    and abs(x["year"]-row["year"])<=2 and
                    (not row.get("market_area") or
                     x.get("market_area")==row.get("market_area")) and
                    x["price"] is not None]
        if candidates:
            ref=statistics.median(candidates)
            baseline.append(abs(ref-actual)/actual*100)
    medium=[e for e in errors if e["confidence"] in ("Medium","High")]
    report={
        "method_version":VERSION,
        "validation_type":"Leave-one-dealership-out comparable advertised asking price (NOT sold price)",
        "sampled":len(targets),"eligible":len(eligible),"evaluated":len(errors),
        "coverage_pct":round(100*len(errors)/max(1,len(targets)),1),
        "medium_high_evaluated":len(medium),
        "median_absolute_pct_error_all":median([x["absolute_error_pct"] for x in errors]),
        "median_absolute_pct_error_medium_high":median(
               [x["absolute_error_pct"] for x in medium]),
        "mean_absolute_pct_error":round(statistics.mean(
               [x["absolute_error_pct"] for x in errors]),2) if errors else None,
        "median_signed_pct_error":median([x["signed_error_pct"] for x in errors]),
        "within_10_percent_pct":round(100*sum(
            e["absolute_error_pct"]<=10 for e in errors)/max(1,len(errors)),1),
        "baseline_median_abs_pct_error":median(baseline),
        "confidence_counts":dict(confidence),
        "not_scored_reasons":dict(reasons),
        "generated_utc":datetime.now(UTC).isoformat(timespec="seconds"),
        "warnings":[
          "Accuracy is calculated against other dealers' ADVERTISED ASKING prices, NOT transaction prices.",
          "Leave-one-dealer-out prevents the target store's listings becoming its own peer benchmarks.",
          "Published trim, powertrain, condition and vehicle history can be missing or wrong.",
          "Price error measures cannot establish that a car is a good purchase.",
          "Evaluate against authorized completed-sale prices before claiming transaction valuation accuracy.",
        ],
    }
    output=folder/"pricing_validation.json"
    output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    parser.add_argument("--limit",type=int,default=850)
    args=parser.parse_args()
    print(json.dumps(validate(args.folder,args.limit),indent=2))
