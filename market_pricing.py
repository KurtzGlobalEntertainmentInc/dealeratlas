"""Evidence-based *asking-price* comparison engine for used and CPO listings.

This is NOT a KBB/MMR valuation, appraised retail value, actual sold price, or
proof a car is a bargain. Comparisons use local indexed dealer *advertisements*
only. Ratings require independent dealer coverage and fresh comparable records.

Market history starts when this app begins recording repeated inventory scans.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
PRICE_MINIMUM = 3000
STALE_DAYS = 7
MIN_COMPS = 4
VERSION = "florida-market-area-v1.3-county-attributed"


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def model_key(value):
    tokens = re.findall(r"[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*", str(value or "").casefold())
    if not tokens:
        return ""
    # Distinct body styles and submodels must NOT be pooled together.
    if tokens[0]=="grand" and len(tokens)>2 and tokens[1]=="cherokee" and tokens[2]=="l":
        return "grand cherokee l"
    if tokens[0] in ("bronco","corolla","wrangler","prius","mustang","civic",
                      "ioniq","tucson","explorer","escape") and len(tokens)>1:
        special={
            "bronco":("sport",),"corolla":("cross",),
            "wrangler":("4xe",),"prius":("prime",),
            "mustang":("mach-e","mach"),
            "civic":("type",),
            "ioniq":("5","6"),"tucson":("hybrid","plug"),
            "explorer":("ev",),"escape":("plug","hybrid"),
        }
        if tokens[1] in special[tokens[0]]:
            if tokens[0]=="mustang" and tokens[1]=="mach" and len(tokens)>2:
                return "mustang mach-e"
            if tokens[0]=="civic" and tokens[1]=="type":
                return "civic type r"
            return " ".join(tokens[:2])
    if tokens[0] in ("grand", "santa", "range", "model", "land", "e", "c", "g", "transit") and len(tokens) > 1:
        return " ".join(tokens[:2])
    if tokens[0] in ("silverado", "sierra", "ram") and len(tokens) > 1 and tokens[1] in ("1500", "2500", "3500"):
        return " ".join(tokens[:2])
    if tokens[0] in ("3", "4", "5", "7") and len(tokens) > 1 and tokens[1] == "series":
        return " ".join(tokens[:2])
    if len(tokens) > 1 and tokens[1] in ("sedan", "hatchback") and tokens[0].startswith("mazda"):
        return " ".join(tokens[:2])
    return tokens[0]


def segment(row):
    return (str(row["make"] or "").casefold().strip(), model_key(row["model"]))


def fuel_family(value):
    value=str(value or "").casefold().strip()
    if not value:return ""
    if "plug" in value and ("hybrid" in value or "phev" in value):
        return "plug-in hybrid"
    if "electric" in value and not any(x in value for x in ("hybrid","mhev","hev")):
        return "electric"
    if "diesel" in value:return "diesel"
    if any(x in value for x in ("hybrid","mhev","hev")):
        return "hybrid"
    if any(x in value for x in ("gasoline","regular","unleaded","premium","gas fuel","gas")):
        return "gasoline"
    return ""

def clean_trim(value):
    value=str(value or "").casefold()
    value=re.sub(r"[^a-z0-9]+"," ",value).strip()
    return "" if value in ("","base","standard","n a","unknown") else value

def strong_fuel_conflict(one,two):
    a=fuel_family(one)
    b=fuel_family(two)
    return bool(a and b and a!=b)

def valid(row, current):
    p = row.get("price")
    y = row.get("year")
    if not isinstance(p, int) or p < PRICE_MINIMUM or p > 500_000:
        return False
    if not isinstance(y, int) or y < 1990 or y > current.year + 2:
        return False
    if str(row.get("status") or "").lower() not in ("listed", ""):
        return False
    if "outofstock" in str(row.get("availability") or "").lower():
        return False
    try:
        observed = datetime.fromisoformat(str(row.get("last_seen_utc") or ""))
        if observed.tzinfo is None:
            return False
        if observed < current - timedelta(days=STALE_DAYS):
            return False
    except (TypeError, ValueError):
        return False
    return bool(segment(row)[0] and segment(row)[1])


def weighted_median(values):
    pairs = sorted(values, key=lambda x: x[0])
    total = sum(weight for _, weight in pairs)
    running = 0
    for value, weight in pairs:
        running += weight
        if running >= total / 2:
            return value
    return pairs[-1][0]


def compensated_price(comp, target):
    """Transparent, conservative heuristic adjustments; not a learned depreciation curve."""
    base = float(comp["price"])
    gap = int(target["year"]) - int(comp["year"])
    # ±5% per model year, limited to 2 model years.
    base *= 1 + max(-2, min(2, gap)) * 0.05
    cm = comp.get("mileage")
    tm = target.get("mileage")
    if isinstance(cm, int) and isinstance(tm, int):
        # $0.07/mile adjustment capped to 15% of comparable asking price.
        adjustment = max(-float(comp["price"]) * 0.15,
                         min(float(comp["price"]) * 0.15, 0.07 * (cm - tm)))
        base += adjustment
    # CPO warranty/certification uplift is only a conservative heuristic.
    if comp.get("condition") == "certified" and target.get("condition") != "certified":
        base *= 0.97
    elif comp.get("condition") != "certified" and target.get("condition") == "certified":
        base *= 1.03
    return max(1000.0, base)


def confidence_level(comps, dealers, relative_spread, exact_year):
    if len(comps) >= 12 and dealers >= 4 and relative_spread < 0.26 and exact_year >= 5:
        return "High"
    if len(comps) >= 7 and dealers >= 3 and relative_spread < 0.37 and exact_year >= 3:
        return "Medium"
    return "Low"


def evaluate_one(target, pool, current):
    if not valid(target, current):
        return {"deal_rating": "Not rated", "market_estimate": None,
                "gap_pct": None, "confidence": "Insufficient data",
                "comp_count": 0, "comp_dealers": 0,
                "reason": "Missing, anomalous, unavailable or stale asking price",
                "comparables": []}
    same = [x for x in pool
            if x["id"] != target["id"]
            and abs(x["year"] - target["year"]) <= 2
            and x["dealer_id"] != target["dealer_id"]
            and (not target.get("vin") or not x.get("vin") or
                 target["vin"] != x["vin"])
            and not strong_fuel_conflict(target.get("fuel"),x.get("fuel"))
            and x.get("price") and x["price"] >= PRICE_MINIMUM]
    # A statewide directory must not silently compare Miami asking prices
    # against unrelated Panhandle retail markets. County-attributed listings
    # use only peers in the same broad Florida market area.
    area=target.get("market_area")
    if area:
        same=[x for x in same if x.get("market_area")==area]
        if len(same)<MIN_COMPS or len({x["dealer_id"] for x in same})<2:
            return {"deal_rating":"Not rated","market_estimate":None,
                    "gap_pct":None,"confidence":"Insufficient local evidence",
                    "comp_count":len(same),
                    "comp_dealers":len({x["dealer_id"] for x in same}),
                    "reason":"Too few comparable advertisements in the same broad Florida market area",
                    "comparables":[]}
    # Prefer exact model-year peers when there are enough dealerships.
    exact_peers=[x for x in same if x["year"]==target["year"]]
    if len(exact_peers)>=MIN_COMPS and len({x["dealer_id"] for x in exact_peers})>=2:
        same=exact_peers
    # Avoid incomparable trim/powertrain bands skewing the peer group.
    prices = [float(x["price"]) for x in same]
    if prices:
        raw_median = statistics.median(prices)
        same = [x for x in same if 0.60 * raw_median <= x["price"] <= 1.65 * raw_median]
    # Independent advertisements: repeated inventory syndication of one VIN
    # must never impersonate several independent comparable vehicles.
    by_vin={}
    without_vin=[]
    for item in same:
        vin=item.get("vin") or ""
        if len(vin)==17:
            if vin not in by_vin or item.get("last_seen_utc","") > by_vin[vin].get("last_seen_utc",""):
                by_vin[vin]=item
        else:
            without_vin.append(item)
    same=list(by_vin.values())+without_vin
    target_trim=clean_trim(target.get("trim"))
    exact_trim=[x for x in same if target_trim and
                clean_trim(x.get("trim"))==target_trim]
    if len(exact_trim)>=MIN_COMPS and len({x["dealer_id"] for x in exact_trim})>=2:
        same=exact_trim
    same.sort(key=lambda x: (
        abs(x["year"]-target["year"]),
        0 if target_trim and clean_trim(x.get("trim"))==target_trim else 1,
        abs((x.get("mileage") or 0)-(target.get("mileage") or 0)),
        -int(x.get("price") or 0),
    ))
    limited=[]
    per_dealer=defaultdict(int)
    for item in same:
        if per_dealer[item["dealer_id"]]>=2:
            continue
        limited.append(item)
        per_dealer[item["dealer_id"]]+=1
    same=limited
    comps = []
    for x in same:
        adjusted = compensated_price(x, target)
        year_dist = abs(x["year"] - target["year"])
        year_weight = (1, 0.7, 0.42)[year_dist]
        mileage_weight = 1.0
        if isinstance(x.get("mileage"), int) and isinstance(target.get("mileage"), int):
            mileage_weight = max(0.45, 1 - abs(x["mileage"] - target["mileage"]) / 160_000)
        trim=clean_trim(target.get("trim"))
        comp_trim=clean_trim(x.get("trim"))
        trim_weight=(1.6 if trim and trim==comp_trim else
                     0.55 if trim and comp_trim and trim!=comp_trim
                     else 0.8)
        weight = year_weight * mileage_weight * trim_weight
        comps.append((x, adjusted, weight))
    dealers = len({x["dealer_id"] for x, _, _ in comps})
    if len(comps) < MIN_COMPS or dealers < 2:
        return {"deal_rating": "Not rated", "market_estimate": None,
                "gap_pct": None, "confidence": "Insufficient data",
                "comp_count": len(comps), "comp_dealers": dealers,
                "reason": "Fewer than four fresh, independent comparable advertisements",
                "comparables": []}
    estimate = weighted_median([(price,weight) for _,price,weight in comps])
    ratio = (float(target["price"]) - estimate) / estimate * 100
    adjusted_prices = [x[1] for x in comps]
    relative_spread = (statistics.pstdev(adjusted_prices) / estimate
                       if len(adjusted_prices) > 1 and estimate else 1)
    exact = sum(x["year"] == target["year"] for x,_,_ in comps)
    confidence = confidence_level(comps, dealers, relative_spread, exact)
    exact_trim_count=sum(1 for x,_,_ in comps
                         if target_trim and clean_trim(x.get("trim"))==target_trim)
    if target_trim and exact_trim_count<3:
        confidence="Low"
    elif not target_trim and confidence=="High":
        confidence="Medium"
    # Distinct vehicle configurations can remain even within the same model.
    # Very broad price distributions should not receive a precise deal score.
    if relative_spread >= 0.55:
        confidence="Low"
    if "market_area" in target and not area:
        # Legacy/uncertain county cannot support a local-market claim.
        confidence="Low"
    if ratio <= -12:
        label = "Great asking price"
    elif ratio <= -5:
        label = "Good asking price"
    elif ratio <= 5:
        label = "Near market"
    elif ratio <= 15:
        label = "Above market"
    else:
        label = "High asking price"
    # Low-confidence peer groups produce indicative signals, not definitive deals.
    if confidence=="Low":
        if ratio <= -5:label="Indicative below peers"
        elif ratio >= 5:label="Indicative above peers"
        else:label="Indicative near peers"
    # Block apparently misparsed monthly payments / deposits masquerading as price.
    if target["price"] < max(PRICE_MINIMUM, estimate * 0.45):
        label = "Price needs verification"
        confidence = "Not rated"
    ranked = sorted(comps, key=lambda rec: (
        abs(rec[0]["year"]-target["year"]),
        abs(rec[0]["price"]-target["price"]),
        -rec[2],
    ))
    examples = [{
        "dealership": x["dealership"], "year": x["year"],
        "make":x["make"], "model":x["model"], "trim": x.get("trim",""),
        "mileage": x.get("mileage"), "price": x["price"],
        "url": x.get("listing_url",""), "adjusted": round(adjusted)
    } for x, adjusted, weight in ranked[:6]]
    return {
        "deal_rating":label,"market_estimate":round(estimate),
        "gap_pct":round(ratio, 1), "confidence":confidence,
        "comp_count":len(comps),"comp_dealers":dealers,
        "reason":("Broad Florida market "+area+". " if area else
                  "Dealer county unconfirmed; comparison is indicative only. ")+
                 "Advertised asking-price comparison, independently deduplicated "
                 "by VIN and capped at two listings per dealer; year, mileage, "
                 "fuel family, known trim and dealer-labeled certification "
                 "considered. Not a transaction valuation; condition, title, "
                 "accidents and options may differ.",
        "comparables":examples,
    }


class MarketEngine:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.path=self.folder/"dealership_research.sqlite3"
        self.init()

    def connect(self):
        db=sqlite3.connect(self.path,timeout=35)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=35000")
        return db

    def init(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS inventory_market_values (
                  vehicle_id TEXT PRIMARY KEY,
                  deal_rating TEXT NOT NULL,
                  market_estimate INTEGER,
                  gap_pct REAL,
                  confidence TEXT NOT NULL,
                  comp_count INTEGER NOT NULL DEFAULT 0,
                  comp_dealers INTEGER NOT NULL DEFAULT 0,
                  reason TEXT NOT NULL,
                  comparables TEXT NOT NULL DEFAULT '[]',
                  evaluated_utc TEXT NOT NULL,
                  method_version TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS inventory_price_history (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  vehicle_id TEXT NOT NULL,
                  recorded_utc TEXT NOT NULL,
                  asking_price INTEGER,
                  availability TEXT DEFAULT '',
                  source_type TEXT DEFAULT '',
                  UNIQUE(vehicle_id,recorded_utc)
                );
                CREATE INDEX IF NOT EXISTS idx_price_history_id_time
                  ON inventory_price_history(vehicle_id,recorded_utc);
                CREATE TABLE IF NOT EXISTS market_segment_history (
                  segment TEXT NOT NULL,
                  observed_utc TEXT NOT NULL,
                  median_asking_price INTEGER NOT NULL,
                  listing_count INTEGER NOT NULL,
                  PRIMARY KEY(segment, observed_utc)
                );
            """)

    def record_observations(self):
        """Backfill baseline for inventory indexed before the price-history upgrade."""
        with self.connect() as db:
            db.execute("""
              INSERT OR IGNORE INTO inventory_price_history(
                 vehicle_id,recorded_utc,asking_price,availability,source_type
              )
              SELECT l.id, l.last_seen_utc, l.price, l.availability, l.source_type
              FROM inventory_listings AS l
              WHERE l.last_seen_utc IS NOT NULL AND l.price >= 3000
            """)

    def evaluate_all(self):
        current=datetime.now(UTC)
        with self.connect() as db:
            rows=[dict(r) for r in db.execute("SELECT * FROM inventory_listings")]
        from database import Repository
        from florida_statewide import COUNTY_MARKET
        dealer_counties={d.id:d.county for d in Repository(self.folder).dealers()}
        for row in rows:
            row["market_area"]=COUNTY_MARKET.get(
                dealer_counties.get(row["dealer_id"],""),"")
        pool=defaultdict(list)
        eligible=[]
        for row in rows:
            if valid(row, current):
                pool[segment(row)].append(row)
                eligible.append(row)
        outputs=[]
        for target in rows:
            outcome=evaluate_one(target,pool.get(segment(target),[]),current)
            outputs.append((
               target["id"], outcome["deal_rating"],outcome["market_estimate"],
               outcome["gap_pct"],outcome["confidence"],outcome["comp_count"],
               outcome["comp_dealers"],outcome["reason"],
               json.dumps(outcome["comparables"],ensure_ascii=False),
               now(),VERSION
            ))
        snapshot_time=now()
        snapshots=[]
        for key,group in pool.items():
            if len(group)>=MIN_COMPS:
                prices=[x["price"] for x in group]
                snapshots.append((" | ".join(key),snapshot_time,
                                  int(statistics.median(prices)),len(group)))
        with self.connect() as db:
            db.executemany("""
                INSERT INTO inventory_market_values(
                  vehicle_id,deal_rating,market_estimate,gap_pct,confidence,
                  comp_count,comp_dealers,reason,comparables,evaluated_utc,method_version
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(vehicle_id) DO UPDATE SET
                  deal_rating=excluded.deal_rating,
                  market_estimate=excluded.market_estimate,
                  gap_pct=excluded.gap_pct,confidence=excluded.confidence,
                  comp_count=excluded.comp_count,comp_dealers=excluded.comp_dealers,
                  reason=excluded.reason,comparables=excluded.comparables,
                  evaluated_utc=excluded.evaluated_utc,
                  method_version=excluded.method_version
            """, outputs)
            db.executemany("""
                INSERT OR REPLACE INTO market_segment_history(
                  segment,observed_utc,median_asking_price,listing_count
                ) VALUES(?,?,?,?)
            """,snapshots)
            db.commit()
        return {"vehicles":len(rows),"eligible":len(eligible),
                "rated":sum(x[1] not in ("Not rated","Price needs verification") for x in outputs),
                "high_confidence":sum(x[4]=="High" for x in outputs),
                "segments":len(snapshots),
                "history_since":self.history_since()}

    def history_since(self):
        with self.connect() as db:
            row=db.execute("SELECT MIN(recorded_utc) FROM inventory_price_history").fetchone()
        return row[0] if row else None

    def price_history(self,vehicle_id,limit=120):
        with self.connect() as db:
            return [dict(x) for x in db.execute("""
                SELECT recorded_utc,asking_price,availability FROM inventory_price_history
                WHERE vehicle_id=? ORDER BY recorded_utc DESC LIMIT ?
            """,(vehicle_id,limit))]

    def comparable_examples(self,vehicle_id):
        with self.connect() as db:
            row=db.execute("SELECT comparables FROM inventory_market_values WHERE vehicle_id=?",
                           (vehicle_id,)).fetchone()
        try:return json.loads(row[0]) if row else []
        except (ValueError,TypeError):return []

    def trend_for(self,make,model,days=7):
        key=" | ".join((str(make).casefold().strip(),model_key(model)))
        since=(datetime.now(UTC)-timedelta(days=days)).isoformat(timespec="seconds")
        with self.connect() as db:
            rows=[dict(x) for x in db.execute("""
              SELECT observed_utc, median_asking_price, listing_count
              FROM market_segment_history WHERE segment=? AND observed_utc>=?
              ORDER BY observed_utc
            """,(key,since))]
        if len(rows)<2:
            return None
        start=datetime.fromisoformat(rows[0]["observed_utc"])
        end=datetime.fromisoformat(rows[-1]["observed_utc"])
        if (end-start)<timedelta(hours=20):
            return None
        start_price=rows[0]["median_asking_price"]
        if not start_price:
            return None
        return round((rows[-1]["median_asking_price"]-start_price)/start_price*100,1)
