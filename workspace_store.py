"""Local-only research workspace state for Dealer Atlas.

The database contains user-created notes, favorite dealer IDs, saved inventory
filters and comparison IDs. Never include workspace.sqlite3 in a public source
repository or telemetry payload. The module never contacts the internet.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WorkspaceStore:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "dealer_atlas_workspace.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS saved_views (
                  id TEXT PRIMARY KEY,
                  title TEXT NOT NULL COLLATE NOCASE UNIQUE,
                  filters_json TEXT NOT NULL,
                  created_utc TEXT NOT NULL,
                  updated_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS research_notes (
                  id TEXT PRIMARY KEY,
                  entity_type TEXT NOT NULL CHECK(entity_type IN ('dealer','vehicle')),
                  entity_id TEXT NOT NULL,
                  body TEXT NOT NULL,
                  created_utc TEXT NOT NULL,
                  updated_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_research_note_entity
                  ON research_notes(entity_type, entity_id, updated_utc);
                CREATE TABLE IF NOT EXISTS favorite_dealers (
                  dealer_id TEXT PRIMARY KEY,
                  added_utc TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def save_view(self, title, filters):
        title = " ".join(str(title or "").strip().split())
        if not (2 <= len(title) <= 64):
            raise ValueError("A view name must be between 2 and 64 characters.")
        if not isinstance(filters, dict):
            raise ValueError("Saved filters must be an object.")
        with self.connect() as db:
            existing = db.execute(
                "SELECT id FROM saved_views WHERE title = ? COLLATE NOCASE",
                (title,)
            ).fetchone()
            identifier = existing["id"] if existing else uuid.uuid4().hex
            now = stamp()
            db.execute("""
                INSERT INTO saved_views(id,title,filters_json,created_utc,updated_utc)
                VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                  title=excluded.title, filters_json=excluded.filters_json,
                  updated_utc=excluded.updated_utc
            """, (identifier, title, json.dumps(filters, sort_keys=True),
                  now, now))
        return identifier

    def views(self):
        with self.connect() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT * FROM saved_views ORDER BY title COLLATE NOCASE")]
        for row in rows:
            try: row["filters"] = json.loads(row.pop("filters_json"))
            except (ValueError, TypeError): row["filters"] = {}
        return rows

    def delete_view(self, identifier):
        with self.connect() as db:
            return db.execute(
                "DELETE FROM saved_views WHERE id=?", (identifier,)
            ).rowcount > 0

    def save_note(self, entity_type, entity_id, body, note_id=None):
        if entity_type not in ("dealer", "vehicle") or not str(entity_id).strip():
            raise ValueError("Choose a dealership or vehicle.")
        body = str(body or "").strip()
        if not body or len(body) > 12000:
            raise ValueError("Notes must contain 1–12,000 characters.")
        identifier = note_id or uuid.uuid4().hex
        with self.connect() as db:
            now = stamp()
            db.execute("""
                INSERT INTO research_notes(
                  id, entity_type, entity_id, body, created_utc, updated_utc
                ) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                  body=excluded.body, updated_utc=excluded.updated_utc
            """, (identifier, entity_type, str(entity_id), body, now, now))
        return identifier

    def notes(self, entity_type=None, entity_id=None, limit=200):
        if entity_type not in (None, "dealer", "vehicle"):
            raise ValueError("Unsupported entity type")
        where=[]; params=[]
        if entity_type:
            where.append("entity_type=?");params.append(entity_type)
        if entity_id:
            where.append("entity_id=?");params.append(str(entity_id))
        statement="SELECT * FROM research_notes"
        if where: statement+=" WHERE "+" AND ".join(where)
        statement+=" ORDER BY updated_utc DESC LIMIT ?"
        params.append(max(1,min(1000,int(limit))))
        with self.connect() as db:
            return [dict(r) for r in db.execute(statement,params)]

    def delete_note(self, identifier):
        with self.connect() as db:
            return db.execute("DELETE FROM research_notes WHERE id=?",
                              (identifier,)).rowcount > 0

    def favorite(self, dealer_id, enabled=True):
        with self.connect() as db:
            if enabled:
                db.execute(
                  "INSERT OR IGNORE INTO favorite_dealers VALUES(?,?)",
                  (str(dealer_id), stamp()))
            else:
                db.execute("DELETE FROM favorite_dealers WHERE dealer_id=?",
                           (str(dealer_id),))

    def favorites(self):
        with self.connect() as db:
            return {r["dealer_id"] for r in db.execute(
                "SELECT dealer_id FROM favorite_dealers")}
