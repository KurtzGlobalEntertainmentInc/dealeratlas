"""Florida statewide dealership coverage and source-attributed license imports.

Stores official FLHSMV license snapshots separately from public-web discovery.
Never implies that a listing is a currently operating retail dealership unless
its source date, license class and status support that conclusion.
"""
from __future__ import annotations
import csv
import hashlib
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

FLORIDA_COUNTIES=(
    "Alachua","Baker","Bay","Bradford","Brevard","Broward","Calhoun",
    "Charlotte","Citrus","Clay","Collier","Columbia","DeSoto","Dixie",
    "Duval","Escambia","Flagler","Franklin","Gadsden","Gilchrist",
    "Glades","Gulf","Hamilton","Hardee","Hendry","Hernando",
    "Highlands","Hillsborough","Holmes","Indian River","Jackson",
    "Jefferson","Lafayette","Lake","Lee","Leon","Levy","Liberty",
    "Madison","Manatee","Marion","Martin","Miami-Dade","Monroe",
    "Nassau","Okaloosa","Okeechobee","Orange","Osceola",
    "Palm Beach","Pasco","Pinellas","Polk","Putnam","Santa Rosa",
    "Sarasota","Seminole","St. Johns","St. Lucie","Sumter",
    "Suwannee","Taylor","Union","Volusia","Wakulla","Walton","Washington"
)
COUNTY_LOOKUP={re.sub(r"[^a-z0-9]","",x.casefold()):x for x in FLORIDA_COUNTIES}
RETAIL_LICENSE_TYPES={"VF":"Franchised new-car retailer","VI":"Independent used-vehicle retailer"}
OTHER_LICENSE_TYPES={"VW":"Wholesale only","VA":"Vehicle auction","SD":"Salvage","SF":"Service-only facility"}
ALL_LICENSE_TYPES=RETAIL_LICENSE_TYPES|OTHER_LICENSE_TYPES

# Broad Florida peer markets, not mileage-based travel radii.
# Use only when the dealership's county is source-attributed.
FLORIDA_MARKETS={
    "Northwest Florida":(
        "Escambia","Santa Rosa","Okaloosa","Walton","Holmes","Washington",
        "Bay","Jackson","Calhoun","Gulf","Franklin","Liberty","Gadsden",
        "Leon","Wakulla","Jefferson","Madison","Taylor","Hamilton"),
    "Northeast & North Central":(
        "Alachua","Baker","Bradford","Clay","Columbia","Dixie","Duval",
        "Flagler","Gilchrist","Lafayette","Levy","Nassau","Putnam",
        "St. Johns","Suwannee","Union"),
    "Central Florida":(
        "Brevard","Lake","Marion","Orange","Osceola","Polk","Seminole",
        "Sumter","Volusia"),
    "Tampa Bay":(
        "Citrus","Hernando","Hillsborough","Pasco","Pinellas","Manatee"),
    "Southwest Florida":(
        "Charlotte","Collier","DeSoto","Glades","Hardee","Hendry",
        "Highlands","Lee","Sarasota"),
    "Southeast Florida":(
        "Broward","Indian River","Martin","Miami-Dade","Monroe",
        "Okeechobee","Palm Beach","St. Lucie"),
}
COUNTY_MARKET={county:market for market,counties in FLORIDA_MARKETS.items()
               for county in counties}
assert set(COUNTY_MARKET)==set(FLORIDA_COUNTIES), "Every Florida county needs a market region"

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def normalized(text):
    return re.sub(r"[^a-z0-9]+","",str(text or "").casefold())

def county_name(raw):
    value=re.sub(r"\s+county$","",str(raw or "").strip(),flags=re.I)
    return COUNTY_LOOKUP.get(normalized(value),"")

def classify(license_type):
    s=str(license_type or "").strip().upper()
    for k in ALL_LICENSE_TYPES:
        if s==k or s.startswith(k+"-") or s.startswith(k+" "):
            return k
    descriptions={
      "franchise":"VF","independent":"VI","wholesale":"VW",
      "auction":"VA","salvage":"SD","service facility":"SF",
    }
    for word,code in descriptions.items():
        if word in s.casefold():return code
    return ""

FIELDS={
    "name":("dealer name","dealership","business name","licensee","name","license name","d/b/a","dba"),
    "county":("county","location county","dealer county"),
    "city":("city","location city","physical city"),
    "address":("address","location address","physical address","street address"),
    "state":("state","location state","physical state"),
    "zip":("zip","zip code","location zip","postal code"),
    "license_number":("license number","license no","license #","dealer license","license"),
    "license_type":("license type","license class","type","dealer type"),
    "status":("license status","status","active status"),
    "website":("website","url","dealer website"),
}
def column_mapping(headers):
    present={normalized(x):x for x in (headers or []) if x}
    result={}
    for field,candidates in FIELDS.items():
        result[field]=next((present[normalized(x)] for x in candidates if normalized(x) in present),"")
    return result

def extract(row,mapping,field):
    return str(row.get(mapping[field],"") or "").strip() if mapping[field] else ""

class FloridaRegistry:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True,exist_ok=True)
        self.dbfile=self.folder/"dealership_research.sqlite3"
        with self.connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS florida_dealer_registry(
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                county TEXT NOT NULL,
                city TEXT DEFAULT '',
                address TEXT DEFAULT '',
                state TEXT DEFAULT 'FL',
                postal_code TEXT DEFAULT '',
                license_type TEXT NOT NULL,
                license_number TEXT DEFAULT '',
                license_status TEXT NOT NULL,
                website TEXT DEFAULT '',
                source_url TEXT NOT NULL,
                source_type TEXT NOT NULL,
                imported_utc TEXT NOT NULL,
                source_date TEXT DEFAULT '',
                source_snapshot TEXT NOT NULL
              );
              CREATE INDEX IF NOT EXISTS idx_fl_registry_county
                ON florida_dealer_registry(county,license_type);
              CREATE INDEX IF NOT EXISTS idx_fl_registry_name
                ON florida_dealer_registry(name);
              CREATE TABLE IF NOT EXISTS florida_registry_imports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,source_url TEXT NOT NULL,
                imported_utc TEXT NOT NULL,rows_valid INTEGER NOT NULL,
                rows_skipped INTEGER NOT NULL,
                source_date TEXT DEFAULT ''
              );
            """)

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.dbfile,timeout=35)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=35000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback();raise
        finally:db.close()

    def import_csv(self,filename,source_url,source_date=""):
        path=Path(filename).expanduser().resolve()
        source_url=str(source_url or "").strip()
        if not source_url.startswith(("https://","http://")):
            raise ValueError("A public source URL is required for the source audit.")
        with path.open("r",encoding="utf-8-sig",newline="") as f:
            reader=csv.DictReader(f)
            mapping=column_mapping(reader.fieldnames)
            if not mapping["name"] or not mapping["county"] or not mapping["license_type"]:
                raise ValueError(
                    "CSV needs dealership name, county and license type columns.")
            records=[];skipped=0;seen=set()
            for line in reader:
                name=extract(line,mapping,"name")[:190]
                county=county_name(extract(line,mapping,"county"))
                typ=classify(extract(line,mapping,"license_type"))
                state=extract(line,mapping,"state").upper() or "FL"
                if not name or not county or typ not in ALL_LICENSE_TYPES or state not in ("FL","FLORIDA"):
                    skipped+=1
                    continue
                city=extract(line,mapping,"city")[:90]
                address=extract(line,mapping,"address")[:225]
                license_number=extract(line,mapping,"license_number")[:70]
                status=extract(line,mapping,"status")[:75] or "Not specified by source"
                website=extract(line,mapping,"website")[:300]
                key=(typ+"|"+normalized(license_number)) if license_number else (
                    typ+"|"+normalized(name)+"|"+normalized(address)+
                    "|"+normalized(city)+"|"+normalized(county))
                identifier=hashlib.sha256(key.encode()).hexdigest()[:32]
                if identifier in seen:
                    skipped+=1
                    continue
                seen.add(identifier)
                records.append((
                    identifier,name,county,city,address,"FL",
                    extract(line,mapping,"zip")[:15],typ,license_number,
                    status,website,source_url,"FLHSMV CSV import",
                    now(),source_date,path.name
                ))
        with self.connect() as db:
            for record in records:
                db.execute("""
                   INSERT INTO florida_dealer_registry(
                     id,name,county,city,address,state,postal_code,license_type,
                     license_number,license_status,website,source_url,source_type,
                     imported_utc,source_date,source_snapshot)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name,county=excluded.county,
                     city=excluded.city,address=excluded.address,
                     postal_code=excluded.postal_code,license_status=excluded.license_status,
                     website=excluded.website,source_url=excluded.source_url,
                     imported_utc=excluded.imported_utc,source_date=excluded.source_date,
                     source_snapshot=excluded.source_snapshot
                """,record)
            db.execute("""
              INSERT INTO florida_registry_imports(
                filename,source_url,imported_utc,rows_valid,rows_skipped,source_date)
              VALUES(?,?,?,?,?,?)
            """,(path.name,source_url,now(),len(records),skipped,source_date))
        return {"accepted_or_updated":len(records),"skipped":skipped,
                "retail":sum(r[7] in RETAIL_LICENSE_TYPES for r in records),
                "other":sum(r[7] not in RETAIL_LICENSE_TYPES for r in records),
                "counties":len({r[2] for r in records})}

    def entries(self,county="",license_type="",limit=30000):
        where=[];params=[]
        if county:
            key=county_name(county)
            if not key:return []
            where.append("county=?");params.append(key)
        if license_type:
            where.append("license_type=?");params.append(license_type)
        sql="SELECT * FROM florida_dealer_registry"
        if where:sql+=" WHERE "+" AND ".join(where)
        sql+=" ORDER BY county,name COLLATE NOCASE LIMIT ?"
        params.append(max(1,min(100000,int(limit))))
        with self.connect() as db:
            return [dict(r) for r in db.execute(sql,params)]

    def county_coverage(self):
        with self.connect() as db:
            rows=[dict(r) for r in db.execute("""
                SELECT county,
                  SUM(CASE WHEN license_type='VF' THEN 1 ELSE 0 END) AS franchise,
                  SUM(CASE WHEN license_type='VI' THEN 1 ELSE 0 END) AS independent,
                  SUM(CASE WHEN license_type NOT IN ('VF','VI') THEN 1 ELSE 0 END) AS other,
                  COUNT(*) AS total
                FROM florida_dealer_registry
                GROUP BY county
            """)]
        found={r["county"]:r for r in rows}
        return [found.get(c,{"county":c,"franchise":0,"independent":0,
                             "other":0,"total":0}) for c in FLORIDA_COUNTIES]

    def summary(self):
        counties=self.county_coverage()
        with self.connect() as db:
            imported=db.execute("SELECT COUNT(*) AS n FROM florida_registry_imports").fetchone()["n"]
            latest=db.execute(
                "SELECT MAX(imported_utc) AS latest FROM florida_registry_imports").fetchone()["latest"]
        return {
            "florida_counties":len(FLORIDA_COUNTIES),
            "counties_with_license_data":sum(x["total"]>0 for x in counties),
            "franchise_licenses":sum(x["franchise"] for x in counties),
            "independent_licenses":sum(x["independent"] for x in counties),
            "other_license_classes":sum(x["other"] for x in counties),
            "imports":imported,"last_import_utc":latest,
            "complete":False,
            "note":"The official registry is incomplete until the current full FLHSMV snapshots are imported and reconciled."
        }

    def export_coverage_audit(self, progress, dealer_counts):
        """Write 67-county source audit with unknown license coverage left blank."""
        folder=self.folder/"reports"
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/(
            "florida_county_source_audit_"+
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")+".csv"
        )
        columns=(
            "County","Discovery status","Last attempted (UTC)",
            "Last successful query (UTC)","OSM candidates currently indexed",
            "Overpass source URL","HTTP status","Source message",
            "Official licenses on file","Franchise VF licenses",
            "Independent VI licenses","Other license classes",
            "License coverage caveat"
        )
        def safe(value):
            if isinstance(value,str) and value.startswith(("=","+","-","@")):
                return "'"+value
            return value
        rows=self.county_coverage()
        with path.open("w",newline="",encoding="utf-8-sig") as handle:
            writer=csv.writer(handle)
            writer.writerow(columns)
            for row in rows:
                county=row["county"]
                status=progress.get(county,{})
                licensed=bool(row["total"])
                writer.writerow([safe(x) for x in (
                    county,status.get("status","Not checked"),
                    status.get("last_attempt_utc",""),
                    status.get("last_success_utc",""),
                    dealer_counts.get(county,0),
                    status.get("source_endpoint",""),
                    status.get("http_status",""),
                    status.get("message",""),
                    row["total"] if licensed else "",
                    row["franchise"] if licensed else "",
                    row["independent"] if licensed else "",
                    row["other"] if licensed else "",
                    "Some imported records; statewide completeness not established"
                    if licensed else
                    "No county license-source data established; blanks are not zero"
                )])
        return path
