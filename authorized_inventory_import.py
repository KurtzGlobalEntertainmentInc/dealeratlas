"""Strict, locally authorized dealership inventory CSV import adapters.

Only public/listing fields are accepted. The source file and customer columns
are never copied into public outputs. Import requires an existing dealer ID.
"""
from __future__ import annotations
import csv
from pathlib import Path
from urllib.parse import urlparse
from database import Repository
from inventory_store import InventoryStore
from new_inventory import NewInventoryStore

COLUMN_ALIASES={
    "vin":("vin","vehicle identification number","vehicle_id_number"),
    "stock":("stock","stock number","stock_no","stock #"),
    "year":("year","model year","model_year"),
    "make":("make","manufacturer"),
    "model":("model","vehicle model"),
    "trim":("trim","grade"),
    "condition":("condition","inventory type","new/used","vehicle type"),
    "price":("price","asking price","internet price","online price"),
    "msrp":("msrp","manufacturer suggested retail price"),
    "mileage":("mileage","miles","odometer"),
    "listing_url":("listing url","listing_url","vehicle url","detail url","url"),
    "fuel":("fuel","fuel type"),
}
REQUIRED=("year","make","model","condition","listing_url")


def alias_map(header):
    lookup={" ".join(str(name or "").casefold().strip().split()):name
            for name in (header or []) if name}
    return {key:next((lookup.get(alias) for alias in variants if alias in lookup),"")
            for key,variants in COLUMN_ALIASES.items()}


def parse_records(path):
    path=Path(path).expanduser().resolve()
    if path.suffix.lower()!=".csv":
        raise ValueError("Choose a CSV inventory feed.")
    if path.stat().st_size>30*1024*1024:
        raise ValueError("Inventory CSV exceeds the 30 MB import limit.")
    accepted=[];rejected=[]
    with path.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        mapping=alias_map(reader.fieldnames)
        missing=[key for key in REQUIRED if not mapping[key]]
        if missing:
            raise ValueError("Missing required CSV columns: "+", ".join(missing))
        for index,line in enumerate(reader,2):
            if index>25005:
                rejected.append({"row":index,"reason":"25,000-row limit reached"})
                break
            row={name:str(line.get(column) or "").strip()
                 for name,column in mapping.items()}
            if not row.get("stock") and not row.get("vin"):
                rejected.append({"row":index,"reason":"Missing VIN or stock number"})
                continue
            if not all(row.get(key) for key in REQUIRED):
                rejected.append({"row":index,"reason":"Missing required vehicle fields"})
                continue
            if row["condition"].casefold() in ("cpo","certified pre-owned"):
                row["condition"]="certified"
            row["condition"]=row["condition"].lower()
            if row["condition"] not in ("new","used","certified"):
                rejected.append({"row":index,"reason":"Unsupported inventory condition"})
                continue
            url=urlparse(row["listing_url"])
            if url.scheme not in ("https","http") or not url.hostname or (
                url.username or url.password):
                rejected.append({"row":index,"reason":"Missing public listing URL"})
                continue
            try:
                row["year"]=int(row["year"])
                row["price"]=int(round(float(row["price"].replace(",","").replace(chr(36),""))))
                row["mileage"]=int(float(row["mileage"].replace(",",""))) if row["mileage"] else None
            except (ValueError,TypeError):
                rejected.append({"row":index,"reason":"Invalid year, price or mileage"})
                continue
            row["source_type"]="authorized CSV dealer feed"
            accepted.append(row)
    return accepted,rejected


def import_authorized_inventory(folder,dealer_id,filepath):
    repo=Repository(folder)
    dealer=repo.dealer(dealer_id)
    if dealer is None or dealer.exclude:
        raise ValueError("Choose a valid existing dealership before importing.")
    items,rejected=parse_records(filepath)
    current=NewInventoryStore(folder)
    previous=InventoryStore(folder)
    new_items=[x for x in items if x["condition"]=="new"]
    used_items=[x for x in items if x["condition"] in ("used","certified")]
    new_count=current.ingest(dealer,new_items) if new_items else 0
    used_count=previous.ingest(dealer,used_items) if used_items else 0
    return {"accepted":new_count+used_count,"new":new_count,
            "used_or_cpo":used_count,"rejected":len(rejected),
            "review":rejected[:150],
            "source":"Dealer-authorized local CSV; supplied source links unverified"}
