"""Completely synthetic sample workspace. Never connects to network.

Run with 'python studio_pro.py --demo'. Demo records are fictional and live in
~/Library/Application Support/DealerAtlas/demo-workspace, never the real data.
"""
from __future__ import annotations
from datetime import datetime,timezone
from pathlib import Path
from core import Dealer,Employee
from database import Repository
from inventory_store import InventoryStore
from new_inventory import NewInventoryStore

def demo_folder():
    return (Path.home()/"Library"/"Application Support"/
            "DealerAtlas"/"demo-workspace")

def seed(folder=None):
    folder=Path(folder or demo_folder()).expanduser().resolve()
    folder.mkdir(parents=True,exist_ok=True)
    repo=Repository(folder)
    existing=repo.dealers()
    if existing:
        return {"already_initialized":True,"dealers":len(existing),
                "path":str(folder)}
    stores=[
        Dealer("SAMPLE · Northgate Motors",city="Orlando",county="Orange",
               brand="Ford",website="https://northgate.invalid/",
               address="100 Example Boulevard, Orlando, FL 32801",
               source="SYNTHETIC DEMO — NO REAL DEALERSHIP"),
        Dealer("SAMPLE · Westview Auto Center",city="Lakeland",county="Polk",
               brand="Toyota",website="https://westview.invalid/",
               address="200 Sample Parkway, Lakeland, FL 33801",
               source="SYNTHETIC DEMO — NO REAL DEALERSHIP"),
        Dealer("SAMPLE · Coastal Car Exchange",city="Fort Lauderdale",
               county="Broward",brand="Chevrolet",
               website="https://coastal.invalid/",
               address="300 Fictional Road, Fort Lauderdale, FL 33301",
               source="SYNTHETIC DEMO — NO REAL DEALERSHIP"),
    ]
    repo.upsert_dealers(stores)
    dealers=repo.dealers()
    used=InventoryStore(folder)
    new=NewInventoryStore(folder)
    for idx,d in enumerate(dealers):
        make=d.brand
        for i in range(5):
            used.ingest(d,[{
                "stock":"DEMO-U-"+str(idx)+"-"+str(i),
                "vin":"",
                "year":2021+i%4,
                "make":make,"model":(
                    {"Ford":"Explorer","Toyota":"RAV4","Chevrolet":"Equinox"}[make]),
                "trim":("XLT" if i%2 else "Base"),
                "condition":"used" if i%3 else "certified",
                "price":19000+idx*2400+i*1525,
                "mileage":9000+i*12900,
                "listing_url":d.website+"demo/used/"+str(i),
                "source_type":"synthetic demonstration"
            }])
        for i in range(3):
            new.ingest(d,[{
                "stock":"DEMO-N-"+str(idx)+"-"+str(i),
                "vin":"","year":2026,
                "make":make,"model":{
                    "Ford":"F-150","Toyota":"Camry","Chevrolet":"Silverado 1500"
                }[make],"trim":"SE",
                "condition":"new",
                "price":32000+idx*5000+i*2200,
                "msrp":35000+idx*5000+i*2300,
                "listing_url":d.website+"demo/new/"+str(i),
                "source_type":"synthetic demonstration"
            }])
    return {"already_initialized":False,"dealers":len(dealers),
            "used_listings":used.count()["total"],
            "new_listings":new.count()["total"],"path":str(folder)}
