"""Conservative, cached, optional VIN specification lookup via NHTSA vPIC.

vPIC's public vehicle decoder reports manufacturer specification fields, NOT
title history, mileage authenticity, condition, installed option packages,
current inventory, pricing, or proof a specific advertised vehicle exists.
Bounded batch processing respects documented vPIC rate controls.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests
from inventory_store import clean_vin

API="https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/"
FIELDS={
  "Make":"make","Model":"model","ModelYear":"model_year",
  "Trim":"trim","BodyClass":"body_class","DriveType":"drive_type",
  "FuelTypePrimary":"fuel_type","EngineCylinders":"cylinders",
  "DisplacementL":"engine_liters","VehicleType":"vehicle_type",
  "ErrorCode":"error_code","ErrorText":"error_text",
}
MAX_PER_RUN=40


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean_value(value):
    s=str(value or "").strip()
    return "" if s.casefold() in ("not applicable","null","none","n/a","unknown") else s[:300]


class VINDecoder:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.path=self.folder/"dealership_research.sqlite3"
        with self.connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS vin_decodes(
                vin TEXT PRIMARY KEY,
                result_status TEXT NOT NULL,
                vehicle_make TEXT DEFAULT '',
                vehicle_model TEXT DEFAULT '',
                model_year TEXT DEFAULT '',
                trim TEXT DEFAULT '',
                body_class TEXT DEFAULT '',
                drive_type TEXT DEFAULT '',
                fuel_type TEXT DEFAULT '',
                cylinders TEXT DEFAULT '',
                engine_liters TEXT DEFAULT '',
                vehicle_type TEXT DEFAULT '',
                api_error_code TEXT DEFAULT '',
                api_error_text TEXT DEFAULT '',
                source_url TEXT NOT NULL,
                decoded_utc TEXT NOT NULL
              );
            """)

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=35)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=35000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback();raise
        finally:
            db.close()

    def record(self,vin,record,source,status):
        with self.connect() as db:
            db.execute("""
              INSERT INTO vin_decodes(
                vin,result_status,vehicle_make,vehicle_model,model_year,
                trim,body_class,drive_type,fuel_type,cylinders,engine_liters,
                vehicle_type,api_error_code,api_error_text,source_url,decoded_utc
              ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(vin) DO UPDATE SET
                result_status=excluded.result_status,
                vehicle_make=excluded.vehicle_make,
                vehicle_model=excluded.vehicle_model,
                model_year=excluded.model_year,trim=excluded.trim,
                body_class=excluded.body_class,drive_type=excluded.drive_type,
                fuel_type=excluded.fuel_type,cylinders=excluded.cylinders,
                engine_liters=excluded.engine_liters,vehicle_type=excluded.vehicle_type,
                api_error_code=excluded.api_error_code,
                api_error_text=excluded.api_error_text,
                source_url=excluded.source_url,decoded_utc=excluded.decoded_utc
            """,(vin,status,record.get("make",""),record.get("model",""),
                  record.get("model_year",""),record.get("trim",""),
                  record.get("body_class",""),record.get("drive_type",""),
                  record.get("fuel_type",""),record.get("cylinders",""),
                  record.get("engine_liters",""),record.get("vehicle_type",""),
                  record.get("error_code",""),record.get("error_text",""),
                  source,utc()))

    def cached(self,vin):
        with self.connect() as db:
            row=db.execute("SELECT * FROM vin_decodes WHERE vin=?",
                           (clean_vin(vin),)).fetchone()
        return dict(row) if row else None

    def summary(self):
        with self.connect() as db:
            rows=db.execute("""
              SELECT result_status,COUNT(*) AS n FROM vin_decodes
              GROUP BY result_status""").fetchall()
        return {r["result_status"]:r["n"] for r in rows}

    @staticmethod
    def interpret(body):
        if not isinstance(body,dict) or not body.get("Results"):
            return None
        value=body["Results"][0]
        if not isinstance(value,dict):
            return None
        record={target:clean_value(value.get(source))
                for source,target in FIELDS.items()}
        code=record["error_code"].split(",",1)[0].strip()
        status=("decoded" if record["make"] and record["model"] and
                (code=="0" or not code) else "incomplete")
        return record,status

    def decode_one(self,vin,model_year=None,session=None,timeout=20):
        vin=clean_vin(vin)
        if not vin:
            raise ValueError("A complete 17-character VIN is required")
        url=API+quote(vin,safe="")
        params={"format":"json"}
        if model_year:
            params["modelyear"]=int(model_year)
        client=session or requests.Session()
        response=client.get(url,params=params,timeout=(8,timeout),
            headers={"Accept":"application/json",
                     "User-Agent":"DealerAtlasResearch/1.1 (public NHTSA lookup)"})
        response.raise_for_status()
        result=self.interpret(response.json())
        if not result:
            raise ValueError("NHTSA returned no usable VIN specification data")
        record,status=result
        self.record(vin,record,response.url,status)
        return self.cached(vin)

    def candidates(self,limit=20,force=False):
        limit=max(1,min(MAX_PER_RUN,int(limit)))
        with self.connect() as db:
            rows=db.execute("""
              SELECT vin,year,make,model FROM inventory_listings
                WHERE vin<>'' AND year IS NOT NULL
              UNION
              SELECT vin,year,make,model FROM new_inventory_listings
                WHERE vin<>'' AND year IS NOT NULL
              ORDER BY year DESC LIMIT 40000
            """).fetchall()
        cutoff=datetime.now(timezone.utc)-timedelta(days=30)
        from collections import Counter
        result=[]
        deferred=[]
        model_counts=Counter()
        seen_vins=set()
        for r in rows:
            vin=clean_vin(r["vin"])
            if not vin or vin in seen_vins:continue
            seen_vins.add(vin)
            prior=self.cached(vin)
            if prior and not force:
                observed=datetime.fromisoformat(prior["decoded_utc"])
                if prior["result_status"]=="decoded" and observed>cutoff:
                    continue
                if prior["result_status"]!="decoded" and observed>datetime.now(
                        timezone.utc)-timedelta(days=3):
                    continue
            key=(str(r["make"]).casefold(),str(r["model"]).casefold())
            if model_counts[key]>=2:
                deferred.append((vin,r["year"]))
                continue
            model_counts[key]+=1
            result.append((vin,r["year"]))
            if len(result)>=limit:
                break
        if len(result)<limit:
            result.extend(deferred[:limit-len(result)])
        return result

    def decode_batch(self,limit=15,pause=2.0):
        candidates=self.candidates(limit)
        stats={"attempted":0,"decoded":0,"incomplete":0,"failed":0,
               "remaining":len(candidates)}
        with requests.Session() as session:
            for vin,model_year in candidates:
                try:
                    response=self.decode_one(vin,model_year,session)
                    stats["attempted"]+=1
                    stats[response["result_status"]]+=1
                    print("VIN",vin,response["result_status"],
                          response["vehicle_make"],response["vehicle_model"],flush=True)
                except requests.exceptions.HTTPError as exc:
                    status=exc.response.status_code if exc.response else 0
                    print("HTTP issue",vin,status,flush=True)
                    stats["failed"]+=1
                    if status in (403,429,503):
                        print("Stopping to respect the VIN service's access limits.",
                              flush=True)
                        break
                except (requests.exceptions.RequestException,ValueError) as exc:
                    stats["failed"]+=1
                    print("Decode unavailable for",vin,str(exc)[:160],flush=True)
                time.sleep(max(1.5,float(pause)))
        return stats

    def potential_mismatch_count(self):
        """Only very strong model-year conflicts. Decoded metadata is not proof."""
        with self.connect() as db:
            return db.execute("""
              SELECT count(*) FROM (
                SELECT DISTINCT d.vin FROM vin_decodes d
                JOIN (
                  SELECT vin,year FROM inventory_listings
                  UNION ALL SELECT vin,year FROM new_inventory_listings
                ) v ON v.vin=d.vin
                WHERE d.result_status='decoded'
                  AND d.model_year GLOB '[0-9][0-9][0-9][0-9]'
                  AND ABS(CAST(d.model_year AS INTEGER)-v.year)>=2
              )
            """).fetchone()[0]


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    parser.add_argument("--limit",type=int,default=15)
    parser.add_argument("--pause",type=float,default=2.0)
    args=parser.parse_args()
    print(VINDecoder(args.folder).decode_batch(args.limit,args.pause))
