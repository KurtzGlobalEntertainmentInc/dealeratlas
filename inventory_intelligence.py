"""Source-quality, dealer identity and VIN-level advertisement history for Dealer Atlas.

Everything here reflects observed public listings and their provenance, NOT
actual sales, manufacturer franchise certification, appraisal or title history.
This module deliberately retains all existing dealership and inventory rows.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import statistics
import unicodedata
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from database import Repository
from inventory_store import InventoryStore, clean_vin
from new_inventory import NewInventoryStore

UTC=timezone.utc


def utcnow():
    return datetime.now(UTC).isoformat(timespec="seconds")


def normalized(value):
    s=unicodedata.normalize("NFKD",str(value or ""))
    s="".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+"," ",s.casefold()).strip()


def domain(url):
    try:
        return (urlsplit(str(url)).hostname or "").casefold().removeprefix("www.")
    except ValueError:
        return ""


def dt(value):
    try:
        value=datetime.fromisoformat(str(value or ""))
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    except (ValueError,TypeError):
        return None


def schema(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS inventory_observations(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        feed TEXT NOT NULL CHECK(feed IN ('new','preowned')),
        listing_id TEXT NOT NULL,
        dealer_id TEXT NOT NULL,
        vin TEXT DEFAULT '',
        stock TEXT DEFAULT '',
        condition TEXT NOT NULL,
        observed_utc TEXT NOT NULL,
        advertised_price INTEGER,
        mileage INTEGER,
        availability TEXT DEFAULT '',
        listing_url TEXT DEFAULT '',
        source_type TEXT DEFAULT '',
        evidence_type TEXT NOT NULL,
        UNIQUE(feed,listing_id,observed_utc,evidence_type)
      );
      CREATE INDEX IF NOT EXISTS idx_obs_vehicle
        ON inventory_observations(feed,listing_id,observed_utc);
      CREATE INDEX IF NOT EXISTS idx_obs_vin
        ON inventory_observations(vin,dealer_id,observed_utc);
      CREATE TABLE IF NOT EXISTS dealer_quality(
        dealer_id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        completeness_score INTEGER NOT NULL,
        website_host TEXT DEFAULT '',
        reasons_json TEXT NOT NULL,
        duplicate_count INTEGER NOT NULL DEFAULT 0,
        latest_new_utc TEXT,
        latest_used_utc TEXT,
        last_evaluated_utc TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS dealer_quality_reviews(
        dealer_id TEXT PRIMARY KEY,
        decision TEXT NOT NULL,
        evidence_url TEXT NOT NULL DEFAULT '',
        reviewer_note TEXT DEFAULT '',
        reviewed_utc TEXT NOT NULL
      );
    """)


class InventoryIntelligence:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.path=self.folder/"dealership_research.sqlite3"
        self.folder.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            schema(db)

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

    @staticmethod
    def append_observation(db,row,feed,evidence_type="live-collection"):
        if feed not in ("new","preowned"):
            raise ValueError("Unknown inventory feed")
        # Preserve same-second price changes during manual/imported scans:
        # event timestamps need microseconds even though listing records and
        # legacy price-history tables use seconds.
        stamp=(datetime.now(UTC).isoformat(timespec="microseconds")
               if evidence_type=="live-collection" else
               str(row.get("last_seen_utc") or utcnow()))
        vin=clean_vin(row.get("vin"))
        db.execute("""
          INSERT OR IGNORE INTO inventory_observations(
            feed,listing_id,dealer_id,vin,stock,condition,observed_utc,
            advertised_price,mileage,availability,listing_url,source_type,evidence_type
          ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,(feed,row["id"],row["dealer_id"],vin,row.get("stock",""),
             row["condition"],stamp,row.get("price"),row.get("mileage"),
             row.get("availability",""),row.get("listing_url",""),
             row.get("source_type",""),evidence_type))

    def migrate_price_only_history(self):
        """Backfill only genuine stored price snapshots, with honest provenance."""
        with self.connect() as db:
            before=db.execute("SELECT count(*) FROM inventory_observations").fetchone()[0]
            db.execute("""
              INSERT OR IGNORE INTO inventory_observations(
               feed,listing_id,dealer_id,vin,stock,condition,observed_utc,
               advertised_price,mileage,availability,listing_url,source_type,evidence_type
              )
              SELECT 'preowned',l.id,l.dealer_id,l.vin,l.stock,l.condition,
               h.recorded_utc,h.asking_price,NULL,
               COALESCE(h.availability,''),l.listing_url,
               COALESCE(h.source_type,''),'historic-price-only'
              FROM inventory_price_history h
              JOIN inventory_listings l ON l.id=h.vehicle_id
              WHERE h.recorded_utc IS NOT NULL
                AND NOT EXISTS (
                  SELECT 1 FROM inventory_observations o
                  WHERE o.feed='preowned' AND o.listing_id=l.id
                    AND ((o.observed_utc=h.recorded_utc) OR
                         (o.evidence_type='live-collection' AND
                          o.advertised_price=h.asking_price AND
                          substr(o.observed_utc,1,19)=substr(h.recorded_utc,1,19)))
                )
            """)
            db.execute("""
              INSERT OR IGNORE INTO inventory_observations(
               feed,listing_id,dealer_id,vin,stock,condition,observed_utc,
               advertised_price,mileage,availability,listing_url,source_type,evidence_type
              )
              SELECT 'new',l.id,l.dealer_id,l.vin,l.stock,l.condition,
               h.observed_utc,h.asking_price,NULL,
               l.availability,l.listing_url,l.source_type,'historic-price-only'
              FROM new_inventory_price_history h
              JOIN new_inventory_listings l ON l.id=h.vehicle_id
              WHERE h.observed_utc IS NOT NULL
                AND NOT EXISTS (
                  SELECT 1 FROM inventory_observations o
                  WHERE o.feed='new' AND o.listing_id=l.id
                    AND ((o.observed_utc=h.observed_utc) OR
                         (o.evidence_type='live-collection' AND
                          o.advertised_price=h.asking_price AND
                          substr(o.observed_utc,1,19)=substr(h.observed_utc,1,19)))
                )
            """)
            after=db.execute("SELECT count(*) FROM inventory_observations").fetchone()[0]
        return after-before

    def lifecycle(self,feed,listing_id):
        if feed not in ("new","preowned"):
            return {}
        with self.connect() as db:
            logs=[dict(row) for row in db.execute("""
              SELECT * FROM inventory_observations
              WHERE feed=? AND listing_id=?
              ORDER BY observed_utc,id
            """,(feed,listing_id))]
            current_table="new_inventory_listings" if feed=="new" else "inventory_listings"
            record=db.execute(f"SELECT * FROM {current_table} WHERE id=?",
                              (listing_id,)).fetchone()
            row=dict(record) if record else None
            same_vin=[]
            if row and clean_vin(row.get("vin")):
                same_vin=[dict(r) for r in db.execute("""
                  SELECT DISTINCT feed,dealer_id,condition,listing_id
                  FROM inventory_observations
                  WHERE vin=? ORDER BY dealer_id
                """,(row["vin"],))]
                if not same_vin:
                    for table,kind in (("inventory_listings","preowned"),
                                       ("new_inventory_listings","new")):
                        same_vin.extend(dict(r)|{"feed":kind} for r in db.execute(
                            f"SELECT DISTINCT dealer_id,id AS listing_id,condition "
                            f"FROM {table} WHERE vin=?",(row["vin"],)))
        prices=[]
        for x in logs:
            price=x.get("advertised_price")
            if price is not None and (not prices or price!=prices[-1]["price"]):
                prices.append({"price":price,"observed_utc":x["observed_utc"],
                               "evidence":x["evidence_type"]})
        return {
            "record":row,
            "observation_count":len(logs),
            "observations":logs[-20:],
            "distinct_price_steps":prices[-30:],
            "price_reductions":sum(prices[i]["price"]<prices[i-1]["price"]
                                   for i in range(1,len(prices))),
            "price_increases":sum(prices[i]["price"]>prices[i-1]["price"]
                                  for i in range(1,len(prices))),
            "first_observed":logs[0]["observed_utc"] if logs else (
                row["first_seen_utc"] if row else ""),
            "last_observed":logs[-1]["observed_utc"] if logs else (
                row["last_seen_utc"] if row else ""),
            "other_dealer_appearances":sorted({
                x["dealer_id"] for x in same_vin if row and
                x["dealer_id"]!=row["dealer_id"]}),
            "other_listing_count":max(0,len(same_vin)-1),
        }

    def evaluate_dealers(self):
        repo=Repository(self.folder)
        dealers=repo.dealers()
        from intelligence_store import IntelligenceStore
        profiles={p["dealer_id"]:p for p in IntelligenceStore(self.folder).profiles()}
        counts=defaultdict(int)
        by_identity=defaultdict(list)
        for d in dealers:
            if d.exclude:
                continue
            by_identity[(normalized(d.name),normalized(d.city))].append(d.id)
        with self.connect() as db:
            latest_new={r["dealer_id"]:dict(r) for r in db.execute(
                  "SELECT * FROM new_inventory_dealer_status")}
            latest_used={r["dealer_id"]:dict(r) for r in db.execute(
                  "SELECT * FROM inventory_dealer_status")}
            reviews={r["dealer_id"]:dict(r) for r in db.execute(
                  "SELECT * FROM dealer_quality_reviews")}
            original_count=db.execute("SELECT COUNT(*) FROM dealer_quality").fetchone()[0]
            tally=Counter()
            for d in dealers:
                p=profiles.get(d.id,{})
                found_new=latest_new.get(d.id,{})
                found_used=latest_used.get(d.id,{})
                issues=[]
                completeness=0
                if d.website:
                    completeness+=15
                    if d.website.startswith("https://"):
                        completeness+=5
                    else:issues.append("Website is not HTTPS")
                else:issues.append("No dealership website")
                if d.city:completeness+=8
                else:issues.append("Missing city")
                if d.brand:completeness+=8
                else:issues.append("Manufacturer brand not established")
                if (p.get("address") or d.address):completeness+=12
                else:issues.append("Street address not verified")
                if p.get("phone"):completeness+=12
                else:issues.append("Business phone not verified")
                if p.get("source_url"):completeness+=5
                if d.staff_url:completeness+=5
                if found_new.get("listings",0)>0:completeness+=15
                else:issues.append("No new-car listing successfully indexed")
                if found_used.get("listings_found",0)>0:completeness+=15
                else:issues.append("No used/CPO listing successfully indexed")
                dup=max(0,len(by_identity[(normalized(d.name),normalized(d.city))])-1)
                if dup:
                    issues.append(f"Potential duplicate dealer name and city ({dup+1} records)")
                    completeness=max(0,completeness-15)
                if d.exclude:
                    status="Excluded from active directory"
                    issues.insert(0,"Excluded; archived for source audit")
                elif d.id in reviews:
                    decision=reviews[d.id]["decision"]
                    status=("Manually verified franchise" if decision=="verified-franchise"
                            else "Manually rejected" if decision=="not-a-franchise"
                            else "Manually reviewed / unresolved")
                elif d.review_status=="confirmed new-car":
                    status="Prior franchise confirmation; source needs recheck"
                elif found_new.get("listings",0)>0:
                    status="Public new inventory observed; franchise unverified"
                elif d.website:
                    status="Discovery candidate — review needed"
                else:
                    status="Incomplete candidate — review needed"
                tally[status]+=1
                db.execute("""
                  INSERT INTO dealer_quality(
                    dealer_id,status,completeness_score,website_host,reasons_json,
                    duplicate_count,latest_new_utc,latest_used_utc,last_evaluated_utc
                  ) VALUES(?,?,?,?,?,?,?,?,?)
                  ON CONFLICT(dealer_id) DO UPDATE SET
                    status=excluded.status,
                    completeness_score=excluded.completeness_score,
                    website_host=excluded.website_host,
                    reasons_json=excluded.reasons_json,
                    duplicate_count=excluded.duplicate_count,
                    latest_new_utc=excluded.latest_new_utc,
                    latest_used_utc=excluded.latest_used_utc,
                    last_evaluated_utc=excluded.last_evaluated_utc
                """,(d.id,status,min(completeness,100),domain(d.website),
                     json.dumps(issues,ensure_ascii=False),dup,
                     found_new.get("last_check_utc"),
                     found_used.get("last_check_utc"),utcnow()))
        return {"dealers":len(dealers),"statuses":dict(tally),
                "previous_reviewed":original_count}

    def quality(self,dealer_id=None):
        with self.connect() as db:
            if dealer_id:
                row=db.execute("""
                    SELECT q.*,r.decision AS review_decision,
                      r.evidence_url AS review_url,
                      r.reviewer_note AS review_note,
                      r.reviewed_utc AS reviewed_utc
                    FROM dealer_quality q LEFT JOIN dealer_quality_reviews r
                    ON q.dealer_id=r.dealer_id
                    WHERE q.dealer_id=?""",(dealer_id,)).fetchone()
                if not row:return None
                item=dict(row);item["reasons"]=json.loads(item.pop("reasons_json"))
                return item
            return [dict(r) | {"reasons":json.loads(r["reasons_json"])}
                    for r in db.execute("""
                        SELECT q.*,r.decision AS review_decision,
                            r.evidence_url AS review_url,
                            r.reviewer_note AS review_note,
                            r.reviewed_utc AS reviewed_utc
                        FROM dealer_quality q LEFT JOIN dealer_quality_reviews r
                        ON q.dealer_id=r.dealer_id""")]

    def set_review(self,dealer_id,decision,evidence_url,reviewer_note):
        if decision not in ("verified-franchise","not-a-franchise","unresolved"):
            raise ValueError("Unknown review decision")
        evidence_url=(evidence_url or "").strip()
        if decision=="verified-franchise" and not evidence_url.startswith("https://"):
            raise ValueError("Verifying a franchise requires a public HTTPS evidence URL")
        if not Repository(self.folder).dealer(dealer_id):
            raise ValueError("Unknown dealership")
        with self.connect() as db:
            db.execute("""
              INSERT INTO dealer_quality_reviews(
                  dealer_id,decision,evidence_url,reviewer_note,reviewed_utc
              ) VALUES(?,?,?,?,?)
              ON CONFLICT(dealer_id) DO UPDATE SET
                decision=excluded.decision,
                evidence_url=excluded.evidence_url,
                reviewer_note=excluded.reviewer_note,
                reviewed_utc=excluded.reviewed_utc
            """,(dealer_id,decision,evidence_url,reviewer_note[:600],utcnow()))
        self.evaluate_dealers()

    def summary(self):
        current=datetime.now(UTC)
        fresh=current-timedelta(hours=48)
        with self.connect() as db:
            def table_rows(table):
                return [dict(r) for r in db.execute(
                    f"SELECT dealer_id,id,vin,price,year,make,model,condition,"
                    f"status,last_seen_utc FROM {table}")]
            used=table_rows("inventory_listings")
            new=table_rows("new_inventory_listings")
            q=[dict(r) for r in db.execute("SELECT * FROM dealer_quality")]
            obs=db.execute("SELECT COUNT(*) FROM inventory_observations").fetchone()[0]
        all_rows=new+used
        vins=defaultdict(set)
        for r in all_rows:
            v=clean_vin(r["vin"])
            if v:
                vins[v].add((r["dealer_id"],r["condition"]))
        same_store_mixed=sum(1 for pairs in vins.values()
             if any(a==b and x!=y for a,x in pairs for b,y in pairs))
        seen_vin_dups=sum(len(pairs)>1 for pairs in vins.values())
        in_date=sum(bool(dt(x["last_seen_utc"])) and
                    dt(x["last_seen_utc"])>=fresh for x in all_rows)
        anomalies=sum(
            x["price"] is not None and
            (x["price"]<9000 if x["condition"]=="new" else x["price"]<3000)
            for x in all_rows)
        return {
            "dealers":len(q),
            "dealer_quality_status":dict(Counter(x["status"] for x in q)),
            "listing_count":len(all_rows),
            "new":len(new),
            "preowned":len(used),
            "vin_coverage_pct":round(100*sum(bool(clean_vin(x["vin"]))
                                         for x in all_rows)/max(1,len(all_rows)),1),
            "fresh_48h":in_date,
            "fresh_pct":round(100*in_date/max(1,len(all_rows)),1),
            "invalid_price_count":anomalies,
            "same_vin_multiple_dealers_or_types":seen_vin_dups,
            "same_store_new_used_conflict":same_store_mixed,
            "duplicate_dealer_name_city_records":sum(x["duplicate_count"]>0 for x in q),
            "historical_observations":obs,
            "generated_utc":utcnow(),
        }

    def export_report(self):
        path=self.folder/"dealer_quality_audit.csv"
        allrows=self.quality()
        with path.open("w",newline="",encoding="utf-8-sig") as f:
            cols=("dealer_id","status","completeness_score","website_host",
                  "duplicate_count","latest_new_utc","latest_used_utc",
                  "issues")
            writer=csv.DictWriter(f,fieldnames=cols)
            writer.writeheader()
            for row in allrows:
                writer.writerow({
                    "dealer_id":row["dealer_id"],
                    "status":row["status"],
                    "completeness_score":row["completeness_score"],
                    "website_host":row["website_host"],
                    "duplicate_count":row["duplicate_count"],
                    "latest_new_utc":row["latest_new_utc"],
                    "latest_used_utc":row["latest_used_utc"],
                    "issues":" | ".join(row["reasons"]),
                })
        return path

    def export_vin_overlap_report(self):
        """Cross-listing VIN alerts; overlaps are not evidence of a completed sale."""
        with self.connect() as db:
            rows=[dict(x) for x in db.execute("""
              SELECT 'new' AS feed,id AS listing_id,dealer_id,dealership,
                 condition,vin,price,first_seen_utc,last_seen_utc,
                 listing_url,status
              FROM new_inventory_listings WHERE vin <> ''
              UNION ALL
              SELECT 'preowned',id,dealer_id,dealership,
                 condition,vin,price,first_seen_utc,last_seen_utc,
                 listing_url,status
              FROM inventory_listings WHERE vin <> ''
            """)]
        groups=defaultdict(list)
        for row in rows:
            vin=clean_vin(row["vin"])
            if vin:groups[vin].append(row)
        output=self.folder/"vin_overlap_audit.csv"
        cols=("vin","distinct_dealers","distinct_conditions","listing_count",
              "dealer_id","dealership","feed","condition","asking_price",
              "observed_first_utc","observed_last_utc","listing_status",
              "listing_url","review_flag")
        count=0
        with output.open("w",newline="",encoding="utf-8-sig") as file:
            writer=csv.DictWriter(file,fieldnames=cols)
            writer.writeheader()
            for vin,group in sorted(groups.items()):
                if len(group)<2:continue
                dealers={r["dealer_id"] for r in group}
                conditions={r["condition"] for r in group}
                same_store_mix=any(
                    a["dealer_id"]==b["dealer_id"] and
                    (a["condition"]=="new")!=(b["condition"]=="new")
                    for a in group for b in group)
                flag=("Same-store new/used classification conflict" if same_store_mix
                      else "Multiple dealer advertisements; check source overlap"
                      if len(dealers)>1 else
                      "Repeated listings at one dealer; possible feed duplication")
                for item in group:
                    result={
                        "vin":vin,
                        "distinct_dealers":len(dealers),
                        "distinct_conditions":", ".join(sorted(conditions)),
                        "listing_count":len(group),
                        "dealer_id":item["dealer_id"],
                        "dealership":item["dealership"],
                        "feed":item["feed"],
                        "condition":item["condition"],
                        "asking_price":item["price"],
                        "observed_first_utc":item["first_seen_utc"],
                        "observed_last_utc":item["last_seen_utc"],
                        "listing_status":item["status"],
                        "listing_url":item["listing_url"],
                        "review_flag":flag
                    }
                    writer.writerow({k:("'"+str(v) if isinstance(v,str)
                        and v.startswith(("=","+","-","@")) else v)
                        for k,v in result.items()})
                    count+=1
        return {"file":str(output),"flagged_vins":sum(len(g)>1
                    for g in groups.values()),"report_rows":count}
