"""Dealer profile inventory-side sales intelligence — NOT sold transaction data."""
from __future__ import annotations
import statistics
from collections import Counter, defaultdict
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sqlite3

CONDITIONS=("new","used","certified")

def parse_utc(s):
    try:
        dt=datetime.fromisoformat(str(s))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError,TypeError):
        return None

def summaries(cars,dealer_id,now=None):
    """All ad counts vs fresh listings distinctly labeled, no sold-price inference."""
    now=now or datetime.now(timezone.utc)
    matches=[row for row in cars if row.get("dealer_id")==dealer_id]
    metrics={}
    recent_date=now-timedelta(days=2)
    new_date=now-timedelta(days=7)
    for kind in CONDITIONS:
        ads=[x for x in matches if x.get("condition")==kind]
        reconfirmed=[x for x in ads if (parse_utc(x.get("last_seen_utc")) or datetime.min.replace(tzinfo=timezone.utc))>=recent_date
               and x.get("status")=="listed"]
        minimum=9000 if kind=="new" else 3000
        prices=[int(x["price"]) for x in reconfirmed
                if isinstance(x.get("price"),int) and x["price"]>=minimum]
        # Historical "newly indexed" is not necessarily dealer-new stock.
        indexed_last_7=sum(1 for x in ads
                    if (parse_utc(x.get("first_seen_utc")) or datetime.min.replace(tzinfo=timezone.utc))>=new_date)
        ages=[(now-parse_utc(x["first_seen_utc"])).total_seconds()/86400
              for x in reconfirmed if parse_utc(x.get("first_seen_utc"))]
        metrics[kind]={
            "indexed":len(ads),
            "reconfirmed":len(reconfirmed),
            "stale_or_unavailable":len(ads)-len(reconfirmed),
            "price_count":len(prices),
            "sum_asking":sum(prices),
            "median_asking":round(statistics.median(prices)) if prices else None,
            "min_asking":min(prices) if prices else None,
            "max_asking":max(prices) if prices else None,
            "indexed_last_7":indexed_last_7,
            "median_days_observed":round(statistics.median(ages),1) if ages else None,
        }
    return metrics

def published_price_moves(folder,dealer_id):
    """Count actual observed price decreases, not purported completed sales."""
    path=Path(folder)/"dealership_research.sqlite3"
    db=sqlite3.connect(path,timeout=20)
    db.row_factory=sqlite3.Row
    result={}
    try:
        for kind,table,hist,times in (
            ("new","new_inventory_listings","new_inventory_price_history","observed_utc"),
            ("used","inventory_listings","inventory_price_history","recorded_utc"),
            ("certified","inventory_listings","inventory_price_history","recorded_utc"),
        ):
            # Use ordered observations, not MIN(price), to establish direction.
            rows=db.execute(f"""
               SELECT l.id AS vehicle_id,h.asking_price AS asking_price,
                      h.{times} AS observed
               FROM {table} l
               JOIN {hist} h ON h.vehicle_id=l.id
               WHERE l.dealer_id=?
                 {"AND l.condition=?" if kind!="new" else ""}
                 AND h.asking_price IS NOT NULL
               ORDER BY l.id,h.{times}
            """,(dealer_id,kind) if kind!="new" else (dealer_id,)).fetchall()
            by_vehicle=defaultdict(list)
            for r in rows:
                by_vehicle[r["vehicle_id"]].append(r["asking_price"])
            changes=[(p[0],p[-1]) for p in by_vehicle.values()
                     if len(p)>=2 and p[0]!=p[-1]]
            result[kind]={
                "drops_observed":sum(new<old for old,new in changes),
                "increases_observed":sum(new>old for old,new in changes),
                "priced_changed":len(changes),
            }
    except sqlite3.OperationalError:
        for kind in CONDITIONS:
            result.setdefault(kind,{
              "drops_observed":0,"increases_observed":0,"priced_changed":0,
            })
    finally:
        db.close()
    return result
