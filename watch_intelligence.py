"""Local competitor watchlists and evidence-aware inventory change events.

This never claims a vehicle sold when an advertisement disappears. A watchlist
first establishes a baseline; it does not generate alerts from old inventory.
The service records only changed, newly observed public advertisements.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

VALID_CONDITIONS = {"", "new", "used", "certified"}
COLUMNS = ("feed", "id", "dealer_id", "dealership", "make", "model", "year",
           "condition", "price", "vin", "stock", "listing_url",
           "last_seen_utc", "status")
KINDS = {"new_listing", "asking_price_drop", "asking_price_rise"}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value):
    try:
        date = datetime.fromisoformat(str(value))
        return date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def as_record(item, feed=None):
    return {
        key: (feed if feed is not None else item.get("feed")) if key == "feed" else item.get(key)
        for key in COLUMNS
    }


class WatchIntelligence:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "dealer_atlas_workspace.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS watch_rules(
                  id TEXT PRIMARY KEY,
                  title TEXT NOT NULL,
                  dealer_id TEXT NOT NULL DEFAULT '',
                  make TEXT NOT NULL DEFAULT '',
                  model TEXT NOT NULL DEFAULT '',
                  condition TEXT NOT NULL DEFAULT '',
                  max_price INTEGER,
                  enabled INTEGER NOT NULL DEFAULT 1,
                  created_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS watch_snapshots(
                  watch_id TEXT PRIMARY KEY,
                  last_snapshot_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS watch_baseline(
                  watch_id TEXT NOT NULL,
                  feed TEXT NOT NULL,
                  listing_id TEXT NOT NULL,
                  price INTEGER,
                  observed_utc TEXT NOT NULL,
                  PRIMARY KEY(watch_id,feed,listing_id)
                );
                CREATE TABLE IF NOT EXISTS watch_events(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  watch_id TEXT NOT NULL,
                  feed TEXT NOT NULL,
                  listing_id TEXT NOT NULL,
                  dealer_id TEXT NOT NULL,
                  dealership TEXT NOT NULL,
                  vehicle TEXT NOT NULL,
                  event_kind TEXT NOT NULL,
                  old_price INTEGER,
                  new_price INTEGER,
                  observed_utc TEXT NOT NULL,
                  recorded_utc TEXT NOT NULL,
                  source_url TEXT DEFAULT '',
                  is_read INTEGER NOT NULL DEFAULT 0,
                  UNIQUE(watch_id,feed,listing_id,event_kind,observed_utc)
                );
                CREATE INDEX IF NOT EXISTS idx_watch_events_recent
                  ON watch_events(recorded_utc DESC);
                CREATE INDEX IF NOT EXISTS idx_watch_baseline_watch
                  ON watch_baseline(watch_id);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=25)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=25000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def create_watch(self, title, dealer_id="", make="", model="",
                     condition="", max_price=None):
        title = " ".join(str(title or "").strip().split())[:80]
        if len(title) < 3:
            raise ValueError("Give the watchlist a descriptive name.")
        if condition not in VALID_CONDITIONS:
            raise ValueError("Unsupported inventory condition.")
        if max_price not in (None, ""):
            max_price = int(max_price)
            if not 1000 <= max_price <= 2000000:
                raise ValueError("Maximum price must be from $1,000 to $2,000,000.")
        else:
            max_price = None
        identifier = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("""
                INSERT INTO watch_rules
                  (id,title,dealer_id,make,model,condition,max_price,created_utc)
                VALUES(?,?,?,?,?,?,?,?)
            """, (identifier,title,str(dealer_id or ""),str(make or "").strip(),
                  str(model or "").strip(),condition,max_price,utc_now()))
        return identifier

    def watches(self):
        with self.connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT * FROM watch_rules ORDER BY enabled DESC,title COLLATE NOCASE")]
        return rows

    def remove_watch(self, identifier):
        with self.connect() as db:
            deleted = db.execute("DELETE FROM watch_rules WHERE id=?",(identifier,)).rowcount
            db.execute("DELETE FROM watch_snapshots WHERE watch_id=?",(identifier,))
            db.execute("DELETE FROM watch_baseline WHERE watch_id=?",(identifier,))
            db.execute("DELETE FROM watch_events WHERE watch_id=?",(identifier,))
            return bool(deleted)

    def set_enabled(self, identifier, enabled):
        with self.connect() as db:
            return bool(db.execute(
                "UPDATE watch_rules SET enabled=? WHERE id=?",
                (int(bool(enabled)),identifier)
            ).rowcount)

    @staticmethod
    def matches(rule, item):
        if rule["dealer_id"] and str(item.get("dealer_id") or "") != rule["dealer_id"]:
            return False
        if rule["make"] and str(item.get("make") or "").casefold() != rule["make"].casefold():
            return False
        if rule["model"] and rule["model"].casefold() not in str(item.get("model") or "").casefold():
            return False
        if rule["condition"] and str(item.get("condition") or "") != rule["condition"]:
            return False
        price = item.get("price")
        if rule["max_price"] is not None and (not isinstance(price,int) or price>rule["max_price"]):
            return False
        return True

    @staticmethod
    def trustworthy_price(item):
        price = item.get("price")
        return (isinstance(price,int) and 1000 <= price <= 2000000 and
                item.get("status") != "price needs verification")

    def snapshot(self, records=None, *, newest_age_days=3):
        """Compare current public inventory; record only new observations.

        A successful inventory service invokes this after completed collection.
        It does not imply any event when an old listing goes missing.
        """
        if records is None:
            records = self.load_inventory()
        watches = [x for x in self.watches() if x["enabled"]]
        cutoff = datetime.now(timezone.utc)-timedelta(days=newest_age_days)
        events = 0
        baselines_added = 0
        watch_counts = {}
        with self.connect() as db:
            for rule in watches:
                wid = rule["id"]
                initialized=bool(db.execute(
                    "SELECT 1 FROM watch_snapshots WHERE watch_id=?",(wid,)
                ).fetchone())
                matched = [as_record(x) for x in records if self.matches(rule,x)]
                for item in matched:
                    feed=item["feed"] or ("new" if item.get("condition")=="new" else "preowned")
                    lid=str(item.get("id") or "")
                    if not lid or feed not in ("new","preowned"):
                        continue
                    observed=parse_time(item.get("last_seen_utc"))
                    if observed is None:
                        continue
                    prior=db.execute("""
                        SELECT price,observed_utc FROM watch_baseline
                        WHERE watch_id=? AND feed=? AND listing_id=?
                    """,(wid,feed,lid)).fetchone()
                    price=item.get("price") if self.trustworthy_price(item) else None
                    if prior is None:
                        db.execute("""
                            INSERT INTO watch_baseline(
                              watch_id,feed,listing_id,price,observed_utc)
                            VALUES(?,?,?,?,?)
                        """,(wid,feed,lid,price,observed.isoformat()))
                        baselines_added+=1
                        if initialized and observed >= cutoff:
                            events+=self._insert_event(
                                db,wid,feed,item,"new_listing",None,price,observed)
                    else:
                        prior_time=parse_time(prior["observed_utc"])
                        if prior_time is not None and observed <= prior_time:
                            continue
                        previous_price=prior["price"]
                        # Comparison only when both asking prices are plausible.
                        if price is not None and previous_price is not None and price!=previous_price:
                            kind=("asking_price_drop" if price<previous_price
                                  else "asking_price_rise")
                            events+=self._insert_event(
                                db,wid,feed,item,kind,previous_price,price,observed)
                        db.execute("""
                            UPDATE watch_baseline SET price=?,observed_utc=?
                            WHERE watch_id=? AND feed=? AND listing_id=?
                        """,(price if price is not None else previous_price,
                             observed.isoformat(),wid,feed,lid))
                db.execute("""
                    INSERT INTO watch_snapshots(watch_id,last_snapshot_utc)
                    VALUES(?,?) ON CONFLICT(watch_id) DO UPDATE SET
                      last_snapshot_utc=excluded.last_snapshot_utc
                """,(wid,utc_now()))
                watch_counts[wid]=len(matched)
        return {"watches":len(watches),"events_added":events,
                "new_baselines":baselines_added,"matches":watch_counts}

    @staticmethod
    def _insert_event(db,wid,feed,item,kind,old,new,observed):
        vehicle=" ".join(str(item.get(key) or "") for key in (
            "year","make","model","trim")).strip()
        current=db.execute("""
            INSERT OR IGNORE INTO watch_events(
              watch_id,feed,listing_id,dealer_id,dealership,vehicle,
              event_kind,old_price,new_price,observed_utc,recorded_utc,source_url)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,(
            wid,feed,str(item["id"]),str(item.get("dealer_id") or ""),
            str(item.get("dealership") or ""),vehicle,kind,old,new,
            observed.isoformat(),utc_now(),str(item.get("listing_url") or "")
        ))
        return 1 if current.rowcount else 0

    def load_inventory(self):
        data=[]
        with sqlite3.connect(self.folder/"dealership_research.sqlite3",timeout=25) as db:
            db.row_factory=sqlite3.Row
            for feed,table in (
                ("new","new_inventory_listings"),
                ("preowned","inventory_listings"),
            ):
                try:
                    sql=("SELECT id,dealer_id,dealership,year,make,model,trim,"
                         "condition,price,vin,stock,listing_url,last_seen_utc,"
                         "status FROM "+table)
                    for row in db.execute(sql):
                        record=dict(row)
                        record["feed"]=feed
                        data.append(record)
                except sqlite3.OperationalError as exc:
                    if "no such table" not in str(exc):raise
        return data

    def events(self, limit=150, only_unread=False, watch_id=""):
        sql=("SELECT e.*, w.title AS watch_title FROM watch_events e "
             "JOIN watch_rules w ON w.id=e.watch_id WHERE 1=1")
        args=[]
        if only_unread:
            sql+=" AND e.is_read=0"
        if watch_id:
            sql+=" AND e.watch_id=?";args.append(watch_id)
        sql+=" ORDER BY e.id DESC LIMIT ?"
        args.append(max(1,min(int(limit),1000)))
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql,args)]

    def mark_read(self, event_id=None):
        with self.connect() as db:
            if event_id is None:
                return db.execute(
                    "UPDATE watch_events SET is_read=1 WHERE is_read=0"
                ).rowcount
            return db.execute(
                "UPDATE watch_events SET is_read=1 WHERE id=?",(event_id,)
            ).rowcount

    def summary(self):
        with self.connect() as db:
            watches=db.execute(
                "SELECT COUNT(*) AS n FROM watch_rules WHERE enabled=1"
            ).fetchone()["n"]
            unread=db.execute(
                "SELECT COUNT(*) AS n FROM watch_events WHERE is_read=0"
            ).fetchone()["n"]
            events=db.execute(
                "SELECT COUNT(*) AS n FROM watch_events"
            ).fetchone()["n"]
        return {"enabled_watches":watches,"unread_events":unread,"events":events}
