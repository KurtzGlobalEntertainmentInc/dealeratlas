"""SQLite extension for dealership profiles, groups, and evidence-backed executives.

Works alongside the ongoing staff crawler without changing its tables.
No private/personal email enrichment or guessed email patterns.
"""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
import csv
import sqlite3
from pathlib import Path

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

GROUP_SEEDS = [
    ("Holler-Classic Automotive Group","https://www.hollerclassic.com/",
     "https://www.hollerclassic.com/about-us","Official group website"),
    ("Mullinax Automotive","https://mullinaxford.com/",
     "https://mullinaxford.com/find-your-mullinax-ford","Official multi-location dealer website"),
    ("Ferman Automotive Group","https://www.fermanauto.com/",
     "https://www.fermanauto.com/about-ferman.htm","Official group website"),
    ("Fields Auto Group","https://www.fieldsauto.com/",
     "https://www.fieldsauto.com/locations/index.htm","Official group website"),
    ("Greenway Automotive Group","https://www.greenwayauto.com/",
     "","Group identity requires website verification"),
    ("Parks Motor Group","https://www.parksmotorgroup.com/",
     "https://www.parksmotorgroup.com/aboutus.aspx","Official Parks Motor Group website"),
    ("Lokey Automotive Group","https://www.lokey.com/",
     "https://www.lokey.com/aboutus.aspx","Official group website"),
    ("AutoNation","https://www.autonation.com/",
     "https://investors.autonation.com/","Corporate source; dealership linkage needs confirmation"),
]

# Published leadership, not proof of ownership and not claimed to be current in 2026.
# Dates intentionally preserve historic provenance.
EXECUTIVE_SEEDS = [
    ("Holler-Classic Automotive Group", "Roger Holler III", "President",
     "", "https://www.hollerclassic.com/press-release/holler-classic-expands-to-south-carolina",
     "Official group release, 2026"),
    ("Holler-Classic Automotive Group", "Chris Holler", "Vice President",
     "", "https://www.hollerclassic.com/about-us",
     "Official group about page; verify current title"),
    ("Holler-Classic Automotive Group", "Jill Holler Rogers", "Vice President",
     "", "https://www.hollerclassic.com/about-us",
     "Official group about page; verify current title"),
    ("Mullinax Automotive", "Jerry Mullinax", "CEO, Mullinax Ford of Central Florida; co-owner of Mullinax Automotive",
     "", "https://mullinaxford.com/blog/mullinax-automotive-announces-purchase-of-2-montgomery-al-dealerships-mullinax-ford-blog",
     "Company announcement (2023); current role not reconfirmed"),
    ("Mullinax Automotive", "Larry Mullinax", "Co-owner",
     "", "https://mullinaxford.com/blog/mullinax-automotive-announces-purchase-of-2-montgomery-al-dealerships-mullinax-ford-blog",
     "Company announcement (2023); current role not reconfirmed"),
    ("Lokey Automotive Group", "Matt Lokey", "President & CEO",
     "", "https://www.lokeyvw.com/about-us/staff/",
     "Official Lokey Volkswagen staff directory; review current group role"),
    ("Lokey Automotive Group", "Angel Aaron", "Chief Financial Officer",
     "", "https://www.lokeykia.com/staff.aspx",
     "Official Lokey Kia staff directory; review current group role"),
]

class IntelligenceStore:
    def __init__(self, folder):
        self.folder=Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True,exist_ok=True)
        self.path=self.folder/"dealership_research.sqlite3"
        self.init()

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=35)
        db.row_factory=sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=35000")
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
            CREATE TABLE IF NOT EXISTS intelligence_groups(
                name TEXT PRIMARY KEY,
                website TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                status TEXT DEFAULT 'unverified',
                updated_utc TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS intelligence_profiles(
                dealer_id TEXT PRIMARY KEY,
                dealership TEXT NOT NULL,
                city TEXT DEFAULT '',
                brand TEXT DEFAULT '',
                website TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                sales_phone TEXT DEFAULT '',
                service_phone TEXT DEFAULT '',
                parts_phone TEXT DEFAULT '',
                finance_phone TEXT DEFAULT '',
                business_email TEXT DEFAULT '',
                opening_hours TEXT DEFAULT '',
                fax TEXT DEFAULT '',
                address TEXT DEFAULT '',
                state TEXT DEFAULT '',
                postal_code TEXT DEFAULT '',
                group_name TEXT DEFAULT '',
                group_status TEXT DEFAULT 'not established',
                group_source TEXT DEFAULT '',
                owner_name TEXT DEFAULT '',
                owner_email TEXT DEFAULT '',
                owner_email_status TEXT DEFAULT 'not published',
                contact_url TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                evidence TEXT DEFAULT '',
                status TEXT DEFAULT 'unreviewed',
                checked_utc TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_intel_group ON intelligence_profiles(group_name);
            CREATE TABLE IF NOT EXISTS intelligence_executives(
                group_name TEXT NOT NULL,
                name TEXT NOT NULL,
                title TEXT DEFAULT '',
                work_email TEXT DEFAULT '',
                email_status TEXT DEFAULT 'not published',
                source_url TEXT DEFAULT '',
                evidence TEXT DEFAULT '',
                verification TEXT DEFAULT 'needs review',
                source_date TEXT DEFAULT '',
                checked_utc TEXT NOT NULL,
                PRIMARY KEY(group_name,name)
            );
            """)
            # Non-destructive schema migration for existing research databases.
            cols = {r["name"] for r in db.execute("PRAGMA table_info(intelligence_profiles)")}
            for col in ("finance_phone", "business_email", "opening_hours", "fax"):
                if col not in cols:
                    db.execute(f"ALTER TABLE intelligence_profiles ADD COLUMN {col} TEXT DEFAULT ''")
        self.seed_groups()

    def seed_groups(self):
        with self.connect() as db:
            for name,site,source,notes in GROUP_SEEDS:
                db.execute("""
                INSERT OR IGNORE INTO intelligence_groups(name,website,source_url,notes,status,updated_utc)
                VALUES(?,?,?,?,?,?)""",(name,site,source,notes,
                    "official public source" if source else "needs review",now()))
            for group,name,title,email,url,evidence in EXECUTIVE_SEEDS:
                db.execute("""
                INSERT OR IGNORE INTO intelligence_executives(
                  group_name,name,title,work_email,email_status,source_url,
                  evidence,verification,source_date,checked_utc)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",(group,name,title,email,
                    "public direct work email" if email else "not published",
                    url,evidence,"published role; current status unverified",
                    "2023" if "2023" in evidence else "2026 or website undated",now()))

    def groups(self):
        with self.connect() as db:
            return [dict(x) for x in db.execute("""
                SELECT g.*,
                (SELECT count(*) FROM intelligence_profiles p WHERE p.group_name=g.name) AS linked_dealerships,
                (SELECT count(*) FROM intelligence_executives e WHERE e.group_name=g.name) AS executives
                FROM intelligence_groups g ORDER BY linked_dealerships DESC,g.name""")]

    def profiles(self):
        with self.connect() as db:
            return [dict(x) for x in db.execute("SELECT * FROM intelligence_profiles ORDER BY city,dealership")]

    def profile_for(self,dealer_id):
        with self.connect() as db:
            row=db.execute("SELECT * FROM intelligence_profiles WHERE dealer_id=?",(dealer_id,)).fetchone()
            return dict(row) if row else None

    def executives(self):
        with self.connect() as db:
            return [dict(x) for x in db.execute(
                "SELECT * FROM intelligence_executives ORDER BY group_name,name")]

    def upsert_group(self,name,website="",source="",notes="",status="published group source"):
        if not name.strip():
            raise ValueError("Group name required")
        with self.connect() as db:
            db.execute("""
            INSERT INTO intelligence_groups(name,website,source_url,notes,status,updated_utc)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET
             website=CASE WHEN excluded.website<>'' THEN excluded.website ELSE website END,
             source_url=CASE WHEN excluded.source_url<>'' THEN excluded.source_url ELSE source_url END,
             notes=CASE WHEN excluded.notes<>'' THEN excluded.notes ELSE notes END,
             status=excluded.status, updated_utc=excluded.updated_utc
            """,(name,website,source,notes,status,now()))

    def save_profile(self,item):
        fields=("dealer_id","dealership","city","brand","website","phone","sales_phone",
                "service_phone","parts_phone","finance_phone","business_email","opening_hours","fax",
                "address","state","postal_code",
                "group_name","group_status","group_source","owner_name","owner_email",
                "owner_email_status","contact_url","source_url","evidence","status","checked_utc")
        row={k:item.get(k,"") for k in fields}
        row["checked_utc"]=row["checked_utc"] or now()
        if not row["dealer_id"]:
            raise ValueError("Missing dealership ID")
        with self.connect() as db:
            existing=db.execute("SELECT * FROM intelligence_profiles WHERE dealer_id=?",(row["dealer_id"],)).fetchone()
            if existing:
                existing=dict(existing)
                # Preserve reviewed/manual values and source-proven owner contact over empty crawled fields.
                if existing.get("status")=="confirmed":
                    for k in ("group_name","group_status","group_source","owner_name",
                              "owner_email","owner_email_status"):
                        if existing.get(k):
                            row[k]=existing[k]
                for k in fields:
                    if not row[k] and existing.get(k):
                        row[k]=existing[k]
            placeholders=",".join("?" for _ in fields)
            update=",".join(f"{k}=excluded.{k}" for k in fields if k!="dealer_id")
            db.execute(f"""INSERT INTO intelligence_profiles({",".join(fields)})
                          VALUES({placeholders})
                          ON CONFLICT(dealer_id) DO UPDATE SET {update}""",
                       tuple(row[f] for f in fields))

    def set_group_for(self,dealer_id,group_name,source="",verified=False):
        with self.connect() as db:
            db.execute("""
            UPDATE intelligence_profiles SET group_name=?,group_status=?,
            group_source=?,status=?,checked_utc=? WHERE dealer_id=?""",
            (group_name,"confirmed by reviewer" if verified else "manual assignment pending review",
             source,"confirmed" if verified else "unreviewed",now(),dealer_id))

    def upsert_executive(self,group,name,title="",email="",url="",evidence="",status="published role; review current status",source_date=""):
        if not group or not name:
            raise ValueError("Group and name required")
        with self.connect() as db:
            db.execute("""
            INSERT INTO intelligence_executives(
              group_name,name,title,work_email,email_status,source_url,evidence,verification,source_date,checked_utc
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(group_name,name) DO UPDATE SET
               title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE title END,
               work_email=CASE WHEN excluded.work_email<>'' THEN excluded.work_email ELSE work_email END,
               email_status=CASE WHEN excluded.work_email<>'' THEN excluded.email_status ELSE email_status END,
               source_url=CASE WHEN excluded.source_url<>'' THEN excluded.source_url ELSE source_url END,
               evidence=CASE WHEN excluded.evidence<>'' THEN excluded.evidence ELSE evidence END,
               verification=excluded.verification,
               source_date=CASE WHEN excluded.source_date<>'' THEN excluded.source_date ELSE source_date END,
               checked_utc=excluded.checked_utc
            """,(group,name,title,email,
                 "published direct professional email" if email else "not published",
                 url,evidence,status,source_date,now()))

    def export(self):
        output={}
        for key,rows in [
            ("dealer_profiles",self.profiles()),
            ("dealer_groups",self.groups()),
            ("group_executives",self.executives())]:
            path=self.folder/(key+".csv")
            with path.open("w",newline="",encoding="utf-8-sig") as f:
                if rows:
                    writer=csv.DictWriter(f,fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
            output[key]=str(path)
        return output
