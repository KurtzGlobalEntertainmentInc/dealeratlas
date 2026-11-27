"""Persistent used-vehicle inventory store for Central Florida Dealership Research Studio.

Listings are observed public advertisements, not proof of sale/transaction.
The same vehicle VIN can appear at different dealers; the dealer ID remains part
of its unique identity. A missing vehicle is not automatically marked sold.
"""
from __future__ import annotations

import csv
import hashlib
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def clean_vin(s):
    value=re.sub(r"[^A-Za-z0-9]","",str(s or "")).upper()
    return value if len(value)==17 and not re.search(r"[IOQ]",value) else ""

def integer(v,minimum=None,maximum=None):
    if v is None or v == "":
        return None
    try:
        if isinstance(v,dict):
            v=v.get("value",v.get("@value"))
        if isinstance(v,str):
            v=re.sub(r"[^0-9.-]","",v)
        n=int(float(v))
    except (TypeError,ValueError,OverflowError):
        return None
    return n if (minimum is None or n>=minimum) and (maximum is None or n<=maximum) else None

def first_str(v):
    if isinstance(v,str):
        return v.strip()
    if isinstance(v,dict):
        return first_str(v.get("name") or v.get("value") or "")
    if isinstance(v,list):
        return first_str(v[0]) if v else ""
    return ""

FIELDS=(
    "id","dealer_id","dealership","city","year","make","model","trim",
    "vin","stock","price","mileage","exterior_color","fuel","transmission",
    "condition","availability","listing_url","image_url","source_type",
    "first_seen_utc","last_seen_utc","last_checked_utc","status",
)

class InventoryStore:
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
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
              CREATE TABLE IF NOT EXISTS inventory_listings (
                id TEXT PRIMARY KEY,
                dealer_id TEXT NOT NULL,
                dealership TEXT NOT NULL,
                city TEXT DEFAULT '',
                year INTEGER,
                make TEXT DEFAULT '',
                model TEXT DEFAULT '',
                trim TEXT DEFAULT '',
                vin TEXT DEFAULT '',
                stock TEXT DEFAULT '',
                price INTEGER,
                mileage INTEGER,
                exterior_color TEXT DEFAULT '',
                fuel TEXT DEFAULT '',
                transmission TEXT DEFAULT '',
                condition TEXT DEFAULT 'used',
                availability TEXT DEFAULT 'unknown',
                listing_url TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                source_type TEXT NOT NULL,
                first_seen_utc TEXT NOT NULL,
                last_seen_utc TEXT NOT NULL,
                last_checked_utc TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'listed'
              );
              CREATE INDEX IF NOT EXISTS idx_inventory_year ON inventory_listings(year);
              CREATE INDEX IF NOT EXISTS idx_inventory_price ON inventory_listings(price);
              CREATE INDEX IF NOT EXISTS idx_inventory_mileage ON inventory_listings(mileage);
              CREATE INDEX IF NOT EXISTS idx_inventory_name ON inventory_listings(make,model);
              CREATE INDEX IF NOT EXISTS idx_inventory_dealer ON inventory_listings(dealer_id);
              CREATE INDEX IF NOT EXISTS idx_inventory_vin ON inventory_listings(vin);
              CREATE TABLE IF NOT EXISTS inventory_price_history (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  vehicle_id TEXT NOT NULL,
                  recorded_utc TEXT NOT NULL,
                  asking_price INTEGER,
                  availability TEXT DEFAULT '',
                  source_type TEXT DEFAULT '',
                  UNIQUE(vehicle_id,recorded_utc)
              );
              CREATE INDEX IF NOT EXISTS idx_price_history_vehicle
                ON inventory_price_history(vehicle_id,recorded_utc);
              CREATE TABLE IF NOT EXISTS inventory_market_values (
                  vehicle_id TEXT PRIMARY KEY,
                  deal_rating TEXT NOT NULL,
                  market_estimate INTEGER,
                  gap_pct REAL,
                  confidence TEXT NOT NULL,
                  comp_count INTEGER DEFAULT 0,
                  comp_dealers INTEGER DEFAULT 0,
                  reason TEXT NOT NULL DEFAULT '',
                  comparables TEXT NOT NULL DEFAULT '[]',
                  evaluated_utc TEXT NOT NULL,
                  method_version TEXT NOT NULL
              );
              CREATE TABLE IF NOT EXISTS inventory_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_utc TEXT NOT NULL,
                finished_utc TEXT,
                state TEXT NOT NULL,
                dealers_total INTEGER NOT NULL DEFAULT 0,
                dealers_done INTEGER NOT NULL DEFAULT 0,
                listings_found INTEGER NOT NULL DEFAULT 0,
                message TEXT DEFAULT ''
              );
              CREATE TABLE IF NOT EXISTS inventory_dealer_status (
                dealer_id TEXT PRIMARY KEY,
                dealership TEXT NOT NULL,
                website TEXT DEFAULT '',
                last_check_utc TEXT NOT NULL,
                status TEXT NOT NULL,
                pages_examined INTEGER NOT NULL DEFAULT 0,
                listings_found INTEGER NOT NULL DEFAULT 0,
                message TEXT DEFAULT ''
              );
            """)

    def begin(self,total):
        with self.connect() as db:
            row=db.execute(
                "INSERT INTO inventory_runs(started_utc,state,dealers_total) VALUES(?,?,?)",
                (utcnow(),"running",total))
            return row.lastrowid

    def update_run(self,run_id,done,found,status="running",message=""):
        with self.connect() as db:
            db.execute("""UPDATE inventory_runs
               SET dealers_done=?, listings_found=?,state=?,message=?,
               finished_utc=CASE WHEN ?='running' THEN finished_utc ELSE ? END
               WHERE id=?""",
               (done,found,status,message[:500],status,utcnow(),run_id))

    def run_status(self):
        with self.connect() as db:
            row=db.execute("SELECT * FROM inventory_runs ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else {}

    def scan_status(self):
        with self.connect() as db:
            rows=db.execute("SELECT * FROM inventory_dealer_status ORDER BY last_check_utc DESC").fetchall()
        return [dict(x) for x in rows]

    def record_scan(self,dealer,status,pages,count,message=""):
        with self.connect() as db:
            db.execute("""INSERT INTO inventory_dealer_status
                (dealer_id,dealership,website,last_check_utc,status,pages_examined,listings_found,message)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(dealer_id) DO UPDATE SET dealership=excluded.dealership,
                website=excluded.website,last_check_utc=excluded.last_check_utc,
                status=excluded.status,pages_examined=excluded.pages_examined,
                listings_found=excluded.listings_found,message=excluded.message""",
                (dealer.id,dealer.name,dealer.website,utcnow(),status,pages,count,message[:500]))

    def _id(self,dealer_id,item):
        vin=clean_vin(item.get("vin"))
        stock=first_str(item.get("stock"))
        url=first_str(item.get("listing_url"))
        key=vin or ("stock:"+stock) if stock else vin or ("url:"+url)
        if not key or key=="url:":
            return ""
        return hashlib.sha256((dealer_id+"\n"+key).encode()).hexdigest()[:28]

    def ingest(self,dealer,items):
        from inventory_intelligence import InventoryIntelligence
        InventoryIntelligence(self.folder)  # Create observation tables before ingest transaction.
        now=utcnow()
        accepted=0
        with self.connect() as db:
            for item in items:
                item=dict(item)
                key=self._id(dealer.id,item)
                if not key:
                    continue
                year=integer(item.get("year"),1880,datetime.now().year+2)
                if year is None:
                    continue
                make=first_str(item.get("make"))[:75]
                model=first_str(item.get("model"))[:110]
                model=re.sub(r"(?i)\s+(?:mileage|miles|vin|stock|price)\s*:.*$", "", model).strip()
                if not make or not model:
                    continue
                # Never add explicitly new cars to used inventory.
                condition=first_str(item.get("condition") or "used").lower()
                if "new" in condition and "renew" not in condition:
                    continue
                condition="certified" if "cert" in condition else "used"
                link=first_str(item.get("listing_url"))
                if link and not link.startswith(("https://","http://")):
                    continue
                price=integer(item.get("price"),1,10000000)
                mileage=integer(item.get("mileage"),0,3000000)
                availability=first_str(item.get("availability") or "unknown")
                if len(availability)>90:
                    availability=availability[:90]
                row={
                    "id":key,"dealer_id":dealer.id,"dealership":dealer.name,
                    "city":dealer.city,"year":year,"make":make,"model":model,
                    "trim":first_str(item.get("trim"))[:100],
                    "vin":clean_vin(item.get("vin")),
                    "stock":first_str(item.get("stock"))[:65],
                    "price":price,"mileage":mileage,
                    "exterior_color":first_str(item.get("exterior_color"))[:80],
                    "fuel":first_str(item.get("fuel"))[:65],
                    "transmission":first_str(item.get("transmission"))[:85],
                    "condition":condition,"availability":availability,
                    "listing_url":link,
                    "image_url":first_str(item.get("image_url"))[:750],
                    "source_type":first_str(item.get("source_type") or "official public website")[:85],
                    "first_seen_utc":now,"last_seen_utc":now,"last_checked_utc":now,
                    "status":("unavailable" if "outofstock" in availability.lower() else
                              "price needs verification" if price is not None and price < 3000 and year >= 2010
                              else "listed"),
                }
                # Don't overwrite useful details with blanks on partial pages.
                previous=db.execute("SELECT * FROM inventory_listings WHERE id=?",(key,)).fetchone()
                if previous:
                    prev=dict(previous)
                    row["first_seen_utc"]=prev["first_seen_utc"]
                    for col in ("price","mileage","vin","stock","trim","exterior_color",
                                "fuel","transmission","image_url","listing_url"):
                        if row[col] is None or row[col]=="":
                            row[col]=prev.get(col)
                values=[row[k] for k in FIELDS]
                cols=",".join(FIELDS)
                placeholders=",".join("?" for _ in FIELDS)
                changes=",".join(f"{k}=excluded.{k}" for k in FIELDS
                                 if k not in ("id","first_seen_utc"))
                db.execute(f"""INSERT INTO inventory_listings ({cols}) VALUES ({placeholders})
                    ON CONFLICT(id) DO UPDATE SET {changes}""",values)
                if row["price"] is not None:
                    db.execute("""INSERT OR IGNORE INTO inventory_price_history(
                       vehicle_id,recorded_utc,asking_price,availability,source_type)
                       VALUES(?,?,?,?,?)""",(key,now,row["price"],
                       row["availability"],row["source_type"]))
                InventoryIntelligence.append_observation(db,row,"preowned")
                accepted+=1
        return accepted

    def listings(self,limit=15000):
        with self.connect() as db:
            rows=db.execute("""
                SELECT l.*, COALESCE(v.deal_rating,'Not rated') AS deal_rating,
                       v.market_estimate, v.gap_pct, v.confidence,
                       COALESCE(v.comp_count,0) AS comp_count,
                       COALESCE(v.comp_dealers,0) AS comp_dealers,
                       COALESCE(v.reason,'Not evaluated yet') AS market_reason,
                       v.evaluated_utc AS market_evaluated_utc
                FROM inventory_listings l
                LEFT JOIN inventory_market_values v ON v.vehicle_id=l.id
                ORDER BY l.last_seen_utc DESC,l.price ASC LIMIT ?""",(min(limit,50000),)).fetchall()
        result=[]
        stale_before=datetime.now(timezone.utc)-timedelta(hours=48)
        for r in rows:
            item=dict(r)
            try:
                last=datetime.fromisoformat(item["last_seen_utc"])
                if last<stale_before and item["status"]=="listed":
                    item["status"]="not recently reconfirmed"
            except (TypeError,ValueError):
                pass
            result.append(item)
        return result

    def count(self):
        with self.connect() as db:
            row=db.execute("""SELECT count(*) AS total,
                count(distinct dealer_id) AS dealerships,
                sum(CASE WHEN price IS NOT NULL THEN 1 ELSE 0 END) AS with_price
                FROM inventory_listings""").fetchone()
        return dict(row)

    def export(self):
        paths={}
        for kind,rows in (("used_vehicles",self.listings(50000)),
                          ("used_inventory_coverage",self.scan_status())):
            path=self.folder/(kind+".csv")
            with path.open("w",newline="",encoding="utf-8-sig") as stream:
                cols=(FIELDS+("freshness_label",)) if False else None
                if rows:
                    cols=list(rows[0].keys())
                    writer=csv.DictWriter(stream,fieldnames=cols)
                    writer.writeheader()
                    writer.writerows(rows)
                else:
                    stream.write((",".join(FIELDS) if kind=="used_vehicles"
                                  else "dealer_id,dealership,website,last_check_utc,status,pages_examined,listings_found,message")+"\n")
            paths[kind]=path
        return paths

    def import_dealer_csv(self,dealer,path):
        """Import dealer-provided permitted feed, not an arbitrary scraped webpage."""
        with open(path,newline="",encoding="utf-8-sig") as stream:
            reader=csv.DictReader(stream)
            if not reader.fieldnames:
                raise ValueError("CSV needs header columns")
            def col(raw,*keys):
                lower={str(k).strip().lower().replace(" ","_"):v for k,v in raw.items() if k}
                for k in keys:
                    if lower.get(k):
                        return lower[k]
                return ""
            items=[]
            for raw in reader:
                if len(items)>=150000:
                    break
                if col(raw,"condition","new_used","vehicle_type","type").lower() in ("new","n"):
                    continue
                items.append({
                   "vin":col(raw,"vin","vehicle_identification_number"),
                   "stock":col(raw,"stock","stock_number","stock_no"),
                   "year":col(raw,"year","model_year"),
                   "make":col(raw,"make","manufacturer"),
                   "model":col(raw,"model"),
                   "trim":col(raw,"trim"),
                   "price":col(raw,"price","selling_price","sale_price"),
                   "mileage":col(raw,"mileage","miles","odometer"),
                   "condition":col(raw,"condition","new_used","vehicle_type") or "used",
                   "exterior_color":col(raw,"exterior_color","color"),
                   "listing_url":col(raw,"vdp_url","listing_url","vehicle_url","url"),
                   "image_url":col(raw,"image_url","photo_url"),
                   "source_type":"dealer-supplied CSV",
                   "availability":col(raw,"availability","status") or "unknown"
                })
        accepted=self.ingest(dealer,items)
        self.record_scan(dealer,"dealer-supplied feed",0,accepted,"Imported authorized CSV")
        return accepted
