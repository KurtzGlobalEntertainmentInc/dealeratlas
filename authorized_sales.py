"""Optional authorized dealer DMS/CRM sale-side records.

Only vehicle/sale aggregates are imported. Customer contact and personal fields
are intentionally ignored even if they exist in source CSV files. Without
an authorized export, reported sold units/revenue must remain unavailable.
"""
from __future__ import annotations
import csv
import hashlib
import sqlite3
from collections import defaultdict
from contextlib import contextmanager
from datetime import date,datetime
from pathlib import Path

from database import Repository
from inventory_store import clean_vin,integer

KINDS={"new","used","certified"}
REQUIRED={"dealer_id","date_sold","condition","sale_price"}
OPTIONAL=("vin","stock","front_gross","back_gross")
FIELDS=("dealer_id","date_sold","condition","sale_price","vin","stock",
        "front_gross","back_gross")


class AuthorizedSales:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.path=self.folder/"dealership_research.sqlite3"
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS authorized_vehicle_sales(
                record_id TEXT PRIMARY KEY,
                dealer_id TEXT NOT NULL,
                date_sold TEXT NOT NULL,
                condition TEXT NOT NULL,
                vin TEXT DEFAULT '',stock TEXT DEFAULT '',
                sale_price INTEGER NOT NULL,
                front_gross INTEGER,back_gross INTEGER,
                import_filename TEXT NOT NULL,
                imported_utc TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_authorized_sales_dealer
                ON authorized_vehicle_sales(dealer_id,date_sold,condition);
            """)

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=35)
        db.row_factory=sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _date(raw):
        try:
            dt=date.fromisoformat(str(raw or "").strip())
            if date(2000,1,1)<=dt<=date.today():
                return dt.isoformat()
        except (TypeError,ValueError):
            pass
        return None

    @staticmethod
    def _gross(value):
        if value in ("",None):
            return None
        try:
            f=float(str(value).strip().replace(",","").replace("$",""))
            if not -1000000 <= f <= 1000000:
                return None
            return round(f)
        except (ValueError,TypeError):
            return None

    def import_csv(self,filepath):
        path=Path(filepath)
        dealers={d.id:d for d in Repository(self.folder).dealers() if not d.exclude}
        accepted=[]
        rejected=0
        with path.open(encoding="utf-8-sig",newline="") as f:
            reader=csv.DictReader(f)
            if not REQUIRED.issubset(set(reader.fieldnames or ())):
                raise ValueError("Required columns: "+", ".join(sorted(REQUIRED)))
            for row in reader:
                dealer=row.get("dealer_id","").strip()
                condition=row.get("condition","").casefold().strip()
                condition={"cpo":"certified","pre-owned":"used",
                           "preowned":"used"}.get(condition,condition)
                when=self._date(row.get("date_sold"))
                price=integer(row.get("sale_price"),1,10000000)
                vin=clean_vin(row.get("vin"))
                stock=str(row.get("stock") or "").strip()[:70]
                if not (dealer in dealers and condition in KINDS and when and price):
                    rejected+=1
                    continue
                # A dealer-origin CSV may omit VIN; stock+date is a fallback
                # only when unique enough to prevent ambiguous deduplication.
                if not vin and not stock:
                    rejected+=1
                    continue
                identity="\n".join((dealer,when,vin or "stock:"+stock))
                record_id=hashlib.sha256(identity.encode()).hexdigest()[:32]
                accepted.append((record_id,dealer,when,condition,vin,stock,price,
                                 self._gross(row.get("front_gross")),
                                 self._gross(row.get("back_gross")),
                                 path.name,datetime.now().astimezone().isoformat()))
        with self.connect() as db:
            for data in accepted:
                db.execute("""
                INSERT INTO authorized_vehicle_sales(
                  record_id,dealer_id,date_sold,condition,vin,stock,sale_price,
                  front_gross,back_gross,import_filename,imported_utc)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(record_id) DO UPDATE SET
                  condition=excluded.condition,
                  sale_price=excluded.sale_price,
                  front_gross=excluded.front_gross,
                  back_gross=excluded.back_gross,
                  import_filename=excluded.import_filename,
                  imported_utc=excluded.imported_utc
                """,data)
        return {"imported_or_updated":len(accepted),"rejected":rejected,
                "dealers":len({x[1] for x in accepted}),
                "source":path.name}

    def metrics(self,dealer_id):
        with self.connect() as db:
            rows=db.execute("""
            SELECT condition,COUNT(*) AS sold_units,
                   SUM(sale_price) AS sales_revenue,
                   AVG(sale_price) AS average_sale_price,
                   SUM(front_gross) AS front_gross,
                   SUM(back_gross) AS back_gross,
                   MIN(date_sold) AS from_date,
                   MAX(date_sold) AS to_date
            FROM authorized_vehicle_sales WHERE dealer_id=?
            GROUP BY condition
            """,(dealer_id,)).fetchall()
        return {row["condition"]:dict(row) for row in rows}

    def total(self):
        with self.connect() as db:
            return db.execute("SELECT COUNT(*) FROM authorized_vehicle_sales").fetchone()[0]
