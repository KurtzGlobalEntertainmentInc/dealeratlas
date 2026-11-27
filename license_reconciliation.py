"""Evidence-first matching of OSM dealership candidates to FLHSMV license records.

Fuzzy scores create review suggestions, never automatic franchise verification.
All official license data remains separate from public map discovery.
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from database import Repository
from florida_statewide import FloridaRegistry, RETAIL_LICENSE_TYPES

IGNORE = {"llc", "inc", "incorporated", "corp", "corporation", "company",
          "co", "the", "of", "florida", "auto", "autos", "automotive",
          "motor", "motors", "dealer", "dealership", "dealers"}
DIRECTIONS = {"north": "n", "south":"s", "east":"e", "west":"w",
              "street":"st", "avenue":"ave", "road":"rd", "boulevard":"blvd",
              "highway":"hwy", "drive":"dr", "lane":"ln"}


def words(value, address=False):
    text=re.sub(r"[^a-z0-9]+"," ",str(value or "").casefold())
    items=text.split()
    if address:
        return [DIRECTIONS.get(x,x) for x in items]
    filtered=[x for x in items if x not in IGNORE]
    return filtered if filtered else items


def similarity(left,right,address=False):
    a=words(left,address)
    b=words(right,address)
    if not a or not b:
        return 0.0
    as_set=set(a);bs_set=set(b)
    overlap=len(as_set&bs_set)/max(1,len(as_set|bs_set))
    sequence=SequenceMatcher(None," ".join(a)," ".join(b)).ratio()
    return round(0.65*overlap+0.35*sequence,3)


def compare_record(dealer,license_entry):
    """Return score and grounded explanations for manual verification."""
    if license_entry["license_type"] not in RETAIL_LICENSE_TYPES:
        return None
    if not dealer.county or dealer.county!=license_entry["county"]:
        return None
    name_sim=similarity(dealer.name,license_entry["name"])
    if name_sim<0.43:
        return None
    city_sim=similarity(dealer.city,license_entry["city"])
    addr_sim=similarity(dealer.address,license_entry["address"],address=True)
    address_known=bool(dealer.address and license_entry.get("address"))
    city_known=bool(dealer.city and license_entry.get("city"))
    if city_known and city_sim<0.48:
        return None
    score=0.6*name_sim+0.27*(addr_sim if address_known else 0)+0.13*(city_sim if city_known else 0)
    # Unavailable location evidence must not be mistaken for strong identity.
    if not address_known:
        score=min(score,0.74)
    if not city_known:
        score=min(score,0.81)
    if address_known and addr_sim<0.32:
        return None
    if score<0.54:
        return None
    factors=[]
    if name_sim>=0.85:factors.append("closely matching business name")
    elif name_sim>=0.65:factors.append("related business name")
    if city_known and city_sim>=0.85:factors.append("matching city")
    if address_known and addr_sim>=0.8:factors.append("closely matching street address")
    elif not address_known:factors.append("street address not established")
    if not city_known:factors.append("city not established")
    factors.append("same recorded Florida county")
    return {
        "dealer_id":dealer.id,"dealer_name":dealer.name,
        "county":dealer.county,"dealer_city":dealer.city,
        "license_id":license_entry["id"],"license_name":license_entry["name"],
        "license_number":license_entry["license_number"],
        "license_type":license_entry["license_type"],
        "license_status":license_entry["license_status"],
        "source_url":license_entry["source_url"],
        "source_date":license_entry["source_date"],
        "score":round(100*score,1),
        "strength":("Strong candidate" if score>=0.85 and
                    address_known and addr_sim>=0.7 else
                    "Needs human review"),
        "evidence":"; ".join(factors)
    }


class LicenseMatcher:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.path=self.folder/"dealer_atlas_workspace.sqlite3"
        self.folder.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS license_reconciliation(
                  dealer_id TEXT NOT NULL,
                  license_id TEXT NOT NULL,
                  decision TEXT NOT NULL
                    CHECK(decision IN ('linked','rejected')),
                  reviewer_note TEXT NOT NULL DEFAULT '',
                  reviewed_utc TEXT NOT NULL,
                  PRIMARY KEY(dealer_id,license_id)
                );
                CREATE INDEX IF NOT EXISTS idx_license_links
                  ON license_reconciliation(dealer_id,decision);
            """)

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=25)
        db.row_factory=sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:db.close()

    def decisions(self):
        with self.connect() as db:
            return {(row["dealer_id"],row["license_id"]):dict(row)
                    for row in db.execute("SELECT * FROM license_reconciliation")}

    def suggest(self,limit=1500):
        entries=FloridaRegistry(self.folder).entries(limit=100000)
        indexed={}
        for entry in entries:
            if entry["license_type"] in RETAIL_LICENSE_TYPES:
                indexed.setdefault(entry["county"],[]).append(entry)
        existing=self.decisions()
        output=[]
        for dealer in Repository(self.folder).dealers():
            if dealer.exclude or not dealer.county:
                continue
            matches=[]
            for license_entry in indexed.get(dealer.county,[]):
                candidate=compare_record(dealer,license_entry)
                if candidate is None:
                    continue
                decision=existing.get((dealer.id,candidate["license_id"]))
                if decision and decision["decision"]=="rejected":
                    continue
                candidate["decision"]=decision["decision"] if decision else "Unreviewed"
                matches.append(candidate)
            matches.sort(key=lambda x:x["score"],reverse=True)
            output.extend(matches[:3])
            if len(output)>=limit:
                break
        return sorted(output,key=lambda x:(x["decision"]!="Unreviewed",-x["score"]))[:limit]

    def decide(self,dealer_id,license_id,decision,note=""):
        if decision not in ("linked","rejected"):
            raise ValueError("Unsupported license reconciliation decision.")
        note=" ".join(str(note or "").strip().split())[:500]
        if not dealer_id or not license_id or not note:
            raise ValueError("A dealership, license record and reviewer explanation are required.")
        repo=Repository(self.folder)
        dealer=repo.dealer(dealer_id)
        if dealer is None or dealer.exclude:
            raise ValueError("Dealer record does not exist or is excluded.")
        license_entry=next((x for x in FloridaRegistry(self.folder).entries()
                            if x["id"]==license_id),None)
        if license_entry is None:
            raise ValueError("License record is no longer in the local source register.")
        if license_entry["county"]!=dealer.county:
            raise ValueError("County mismatch; source identity must be reviewed before linking.")
        if license_entry["license_type"] not in RETAIL_LICENSE_TYPES:
            raise ValueError("This is not a VF/VI retail dealer license.")
        if decision=="linked" and compare_record(dealer,license_entry) is None:
            raise ValueError("Insufficient evidence to suggest this record match.")
        with self.connect() as db:
            if decision=="linked":
                # One official license must not be silently assigned to two stores.
                conflict=db.execute("""
                  SELECT dealer_id FROM license_reconciliation
                  WHERE license_id=? AND decision='linked' AND dealer_id<>?
                """,(license_id,dealer_id)).fetchone()
                if conflict:
                    raise ValueError("This license has already been linked to another store.")
            db.execute("""
              INSERT INTO license_reconciliation(
                dealer_id,license_id,decision,reviewer_note,reviewed_utc)
              VALUES(?,?,?,?,?)
              ON CONFLICT(dealer_id,license_id) DO UPDATE SET
                decision=excluded.decision,
                reviewer_note=excluded.reviewer_note,
                reviewed_utc=excluded.reviewed_utc
            """,(dealer_id,license_id,decision,note,
                 datetime.now(timezone.utc).isoformat(timespec="seconds")))
        return True

    def linked(self,dealer_id=""):
        selected=[x for x in self.decisions().values()
                  if x["decision"]=="linked" and
                  (not dealer_id or x["dealer_id"]==dealer_id)]
        registry={x["id"]:x for x in FloridaRegistry(self.folder).entries()}
        return [{**link,
                 "license":registry.get(link["license_id"],{})}
                for link in selected]

    def summary(self):
        items=list(self.decisions().values())
        return {"linked":sum(x["decision"]=="linked" for x in items),
                "rejected":sum(x["decision"]=="rejected" for x in items),
                "suggestions":len(self.suggest())}
