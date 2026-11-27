"""Local SQLite storage for discovery results and human review.

A database keeps the scanner restartable and preserves manual review across rescans.
Raw page bodies, browser cookies and API credentials are never saved.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import asdict, fields
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from core import Dealer, Employee, GeneralContact, host, merge_people, merge_general, write_csv, load_dealers


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").casefold())


def digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:24]


def osm_source_ref(d: Dealer) -> str:
    for source in (d.source or "").split(" | "):
        source=source.strip().rstrip("/")
        if source.startswith("https://www.openstreetmap.org/"):
            parts=source.rsplit("/",2)
            if len(parts)==3 and parts[-2] in ("node","way","relation") and parts[-1].isdigit():
                return parts[-2]+"/"+parts[-1]
    return ""


def dealer_identity(d: Dealer) -> str:
    # Named OSM car-dealer nodes/ways have immutable identifiers. A chain
    # sharing one brand/website/name cannot erase other retail locations.
    osm_ref=osm_source_ref(d)
    if osm_ref and d.county:
        return norm(d.name)+"|osm:"+osm_ref
    return norm(d.name)+"|"+(host(d.website) or norm(d.city) or norm(d.address)
                              or norm(d.county) or norm(d.source))


def same_site_record(existing: Dealer, incoming: Dealer) -> bool:
    if norm(existing.name)!=norm(incoming.name):
        return False
    if existing.county and incoming.county and norm(existing.county)!=norm(incoming.county):
        return False
    if existing.city and incoming.city and norm(existing.city)!=norm(incoming.city):
        return False
    if existing.address and incoming.address and norm(existing.address)!=norm(incoming.address):
        return False
    if existing.website and incoming.website and host(existing.website)!=host(incoming.website):
        return False
    old_ref=osm_source_ref(existing)
    new_ref=osm_source_ref(incoming)
    if old_ref and new_ref:
        return old_ref==new_ref
    if existing.address and incoming.address:
        return norm(existing.address)==norm(incoming.address)
    if existing.website and incoming.website and host(existing.website)==host(incoming.website):
        return bool(existing.city and incoming.city or
                    existing.county and incoming.county or
                    not existing.county and not incoming.county)
    # One location in the same city is plausible when the old record lacks
    # a source ID, but do not silently merge two source-backed OSM stores.
    if existing.city and incoming.city and norm(existing.city)==norm(incoming.city):
        return not (old_ref and new_ref and old_ref!=new_ref)
    return False


def employee_identity(dealer_id: str, name: str) -> str:
    return digest(dealer_id, norm(name))


def _from_payload(payload: str, cls: type):
    values = json.loads(payload)
    valid = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in values.items() if k in valid})


class Repository:
    def __init__(self, folder: Path):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "dealership_research.sqlite3"
        self.init()
        self._migrate_legacy_if_present()

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=35)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA busy_timeout=35000')
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def init(self):
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS dealers (
                    id TEXT PRIMARY KEY, identity TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL, city TEXT, website TEXT, review_status TEXT,
                    excluded INTEGER DEFAULT 0, scan_status TEXT,
                    payload TEXT NOT NULL, updated_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_dealers_name ON dealers(name);
                CREATE TABLE IF NOT EXISTS employees (
                    id TEXT PRIMARY KEY, dealer_id TEXT NOT NULL REFERENCES dealers(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, email TEXT, review_status TEXT,
                    payload TEXT NOT NULL, updated_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_staff_dealer ON employees(dealer_id);
                CREATE INDEX IF NOT EXISTS idx_staff_email ON employees(email);
                CREATE TABLE IF NOT EXISTS general_contacts (
                    id TEXT PRIMARY KEY, dealer_id TEXT NOT NULL REFERENCES dealers(id) ON DELETE CASCADE,
                    email TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS crawl_pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, dealer_id TEXT NOT NULL,
                    page_url TEXT NOT NULL, status TEXT NOT NULL, people INTEGER NOT NULL,
                    found_utc TEXT NOT NULL,
                    UNIQUE(dealer_id,page_url)
                );
                CREATE TABLE IF NOT EXISTS suppression (
                    email TEXT PRIMARY KEY, reason TEXT DEFAULT '', added_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_utc TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
                    started_utc TEXT NOT NULL, completed_utc TEXT,
                    state TEXT NOT NULL, details TEXT DEFAULT ''
                );
            """)

    def _migrate_legacy_if_present(self):
        """One-time, non-destructive import of the prototype's CSV exports."""
        old = self.folder / 'dealerships.csv'
        if not old.is_file():
            return
        with self.connect() as db:
            if db.execute('SELECT count(*) FROM dealers').fetchone()[0] > 0:
                return
        try:
            dealers = load_dealers(old)
        except (OSError, ValueError, TypeError):
            return
        if not dealers:
            return
        self.upsert_dealers(dealers)
        by_identity = {dealer_identity(d): d for d in self.dealers()}
        by_name = {norm(d.name): d for d in self.dealers()}
        import csv
        for filename, cls, table in (
                ('employees.csv', Employee, 'employees'),
                ('general_contacts.csv', GeneralContact, 'general_contacts')):
            path = self.folder / filename
            if not path.is_file():
                continue
            try:
                with path.open('r', newline='', encoding='utf-8-sig') as handle:
                    records = list(csv.DictReader(handle))
            except OSError:
                continue
            with self.connect() as db:
                for row in records:
                    try:
                        allowed = {field.name for field in fields(cls)}
                        obj = cls(**{k: v for k, v in row.items() if k in allowed})
                    except (TypeError, ValueError):
                        continue
                    dealer = (by_identity.get(norm(obj.dealership) + '|' + host(getattr(obj, 'website', '')))
                              or by_name.get(norm(obj.dealership)))
                    if dealer is None:
                        continue
                    obj.dealer_id = dealer.id
                    if table == 'employees':
                        obj.id = employee_identity(dealer.id, obj.name)
                        db.execute('''INSERT OR IGNORE INTO employees
                            (id,dealer_id,name,email,review_status,payload,updated_utc) VALUES(?,?,?,?,?,?,?)''',
                            (obj.id, dealer.id, obj.name, obj.email, obj.review_status,
                             json.dumps(asdict(obj)), now()))
                    else:
                        obj.id = digest(dealer.id, obj.email)
                        db.execute('''INSERT OR IGNORE INTO general_contacts
                            (id,dealer_id,email,payload) VALUES(?,?,?,?)''',
                            (obj.id, dealer.id, obj.email, json.dumps(asdict(obj))))
        self.log('IMPORT', 'Imported previous CSV exports into local SQLite database without modifying originals')

    def upsert_dealers(self, items: Iterable[Dealer]) -> int:
        count = 0
        with self.connect() as db:
            for d in items:
                identity = dealer_identity(d)
                if not norm(d.name):
                    continue
                row = db.execute("SELECT id,payload FROM dealers WHERE identity=?", (identity,)).fetchone()
                if row is None:
                    # Do not merge named businesses across counties on the
                    # basis of a name and missing website alone.
                    options=db.execute(
                        "SELECT id,payload FROM dealers WHERE lower(name)=lower(?)",
                        (d.name,)).fetchall()
                    row=next((candidate for candidate in options
                              if same_site_record(
                                  _from_payload(candidate["payload"],Dealer),d)),None)
                if row:
                    old = _from_payload(row['payload'], Dealer)
                    d.id = row['id']
                    if old.review_status != 'unreviewed':
                        d.review_status = old.review_status
                    d.exclude = old.exclude
                    d.last_scanned = old.last_scanned or d.last_scanned
                    if old.scan_status not in ('not scanned', ''):
                        d.scan_status = old.scan_status
                        d.pages_scanned = old.pages_scanned
                        d.employees_found = old.employees_found
                        d.direct_emails_found = old.direct_emails_found
                    if old.staff_url and not d.staff_url:
                        d.staff_url = old.staff_url
                    if old.notes and not d.notes:
                        d.notes = old.notes
                    if old.website and not d.website:
                        d.website = old.website
                    if old.brand and not d.brand:
                        d.brand = old.brand
                    if old.city and not d.city:
                        d.city = old.city
                    if old.county and not d.county:
                        d.county = old.county
                    if old.address and not d.address:
                        d.address=old.address
                    sources = list(dict.fromkeys(filter(None, (old.source + ' | ' + d.source).split(' | '))))
                    d.source = ' | '.join(sources)
                    if old.discovery_status in ('confirmed new-car dealer', 'excluded: not new-car'):
                        d.discovery_status = old.discovery_status
                else:
                    d.id = d.id or digest(identity)
                # preserve an existing identity if this changed a website after later discovery
                collision = db.execute('SELECT id FROM dealers WHERE identity=?', (dealer_identity(d),)).fetchone()
                if collision and collision['id'] != d.id:
                    # Avoid accidental duplicate overwrite; preserve independently reviewed record.
                    d.id = collision['id']
                db.execute("""INSERT INTO dealers (id,identity,name,city,website,review_status,excluded,scan_status,payload,updated_utc)
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET
                    identity=excluded.identity,name=excluded.name,city=excluded.city,website=excluded.website,
                    review_status=excluded.review_status,excluded=excluded.excluded,scan_status=excluded.scan_status,
                    payload=excluded.payload,updated_utc=excluded.updated_utc""",
                           (d.id, dealer_identity(d), d.name, d.city, d.website, d.review_status,
                            int(d.exclude), d.scan_status, json.dumps(asdict(d)), now()))
                count += 1
        return count

    def dealers(self) -> list[Dealer]:
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM dealers ORDER BY city COLLATE NOCASE,name COLLATE NOCASE').fetchall()
        return [_from_payload(r['payload'], Dealer) for r in rows]

    def dealer(self, dealer_id: str) -> Dealer | None:
        with self.connect() as db:
            row = db.execute('SELECT payload FROM dealers WHERE id=?', (dealer_id,)).fetchone()
        return _from_payload(row['payload'], Dealer) if row else None

    def update_dealer(self, d: Dealer):
        if not d.id:
            self.upsert_dealers([d])
            return
        with self.connect() as db:
            db.execute("""UPDATE dealers SET identity=?,name=?,city=?,website=?,review_status=?,excluded=?,
                scan_status=?,payload=?,updated_utc=? WHERE id=?""",
                (dealer_identity(d), d.name, d.city, d.website, d.review_status, int(d.exclude),
                 d.scan_status, json.dumps(asdict(d)), now(), d.id))

    def employees(self, dealer_id: str | None = None) -> list[Employee]:
        with self.connect() as db:
            if dealer_id:
                rows = db.execute('SELECT payload FROM employees WHERE dealer_id=? ORDER BY name COLLATE NOCASE', (dealer_id,)).fetchall()
            else:
                rows = db.execute('SELECT payload FROM employees ORDER BY name COLLATE NOCASE').fetchall()
        return [_from_payload(row['payload'], Employee) for row in rows]

    def contacts(self) -> list[GeneralContact]:
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM general_contacts ORDER BY email').fetchall()
        return [_from_payload(row['payload'], GeneralContact) for row in rows]

    def replace_scan(self, dealer: Dealer, people: list[Employee], contacts: list[GeneralContact],
                     scanned_pages: list[tuple[str, str, int]]):
        if not dealer.id:
            raise ValueError('Dealer must be stored before scanning')
        previous = {norm(x.name): x for x in self.employees(dealer.id)}
        dealer.last_scanned = now()
        with self.connect() as db:
            db.execute('DELETE FROM employees WHERE dealer_id=?', (dealer.id,))
            db.execute('DELETE FROM general_contacts WHERE dealer_id=?', (dealer.id,))
            db.execute('DELETE FROM crawl_pages WHERE dealer_id=?', (dealer.id,))
            for p in merge_people(people):
                p.dealer_id = dealer.id
                p.id = employee_identity(dealer.id, p.name)
                older = previous.get(norm(p.name))
                if older:
                    p.review_status = older.review_status
                db.execute('''INSERT INTO employees (id,dealer_id,name,email,review_status,payload,updated_utc)
                               VALUES(?,?,?,?,?,?,?)''',
                           (p.id, dealer.id, p.name, p.email, p.review_status, json.dumps(asdict(p)), now()))
            for c in merge_general(contacts):
                c.dealer_id = dealer.id
                c.id = digest(dealer.id, c.email)
                db.execute('INSERT INTO general_contacts (id,dealer_id,email,payload) VALUES(?,?,?,?)',
                           (c.id, dealer.id, c.email, json.dumps(asdict(c))))
            for url, state, count in scanned_pages:
                db.execute('''INSERT OR REPLACE INTO crawl_pages(dealer_id,page_url,status,people,found_utc)
                              VALUES(?,?,?,?,?)''', (dealer.id, url, state, count, now()))
            db.execute('''UPDATE dealers SET identity=?, name=?,city=?,website=?,review_status=?,excluded=?,
                          scan_status=?,payload=?,updated_utc=? WHERE id=?''',
                       (dealer_identity(dealer), dealer.name, dealer.city, dealer.website,
                        dealer.review_status, int(dealer.exclude), dealer.scan_status,
                        json.dumps(asdict(dealer)), now(), dealer.id))

    def update_employee_review(self, employee_id: str, state: str):
        if state not in ('unreviewed', 'confirmed', 'incorrect', 'do not contact'):
            raise ValueError(state)
        with self.connect() as db:
            row = db.execute('SELECT payload FROM employees WHERE id=?', (employee_id,)).fetchone()
            if not row:
                return
            person = _from_payload(row['payload'], Employee)
            person.review_status = state
            db.execute('UPDATE employees SET review_status=?,payload=?,updated_utc=? WHERE id=?',
                       (state, json.dumps(asdict(person)), now(), employee_id))

    def suppress(self, email: str, reason: str = ''):
        email = email.strip().casefold()
        if not email or '@' not in email:
            raise ValueError('A valid email is required')
        with self.connect() as db:
            db.execute('INSERT INTO suppression (email,reason,added_utc) VALUES(?,?,?) ON CONFLICT(email) DO UPDATE SET reason=excluded.reason',
                       (email, reason, now()))

    def unsuppress(self, email: str):
        with self.connect() as db:
            db.execute('DELETE FROM suppression WHERE email=?', (email.strip().casefold(),))

    def suppressed(self) -> dict[str, str]:
        with self.connect() as db:
            return {r['email']: r['reason'] for r in db.execute('SELECT email,reason FROM suppression')}

    def pages(self) -> list[dict]:
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM crawl_pages ORDER BY found_utc DESC, id DESC')]

    def log(self, level: str, message: str):
        with self.connect() as db:
            db.execute('INSERT INTO activity (created_utc,level,message) VALUES(?,?,?)',
                       (now(), level.upper(), message[:4000]))

    def history(self, limit: int = 5000) -> list[str]:
        with self.connect() as db:
            rows = db.execute('SELECT created_utc,level,message FROM activity ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        return [f"[{r['created_utc']}] {r['level']}: {r['message']}" for r in reversed(rows)]

    def start_run(self, kind: str) -> int:
        with self.connect() as db:
            cur = db.execute('INSERT INTO runs (kind,started_utc,state) VALUES(?,?,?)', (kind, now(), 'running'))
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, state: str, details: str = ''):
        with self.connect() as db:
            db.execute('UPDATE runs SET completed_utc=?,state=?,details=? WHERE id=?',
                       (now(), state, details, run_id))

    def export(self) -> dict[str, Path]:
        dealers = self.dealers()
        people = self.employees()
        contacts = self.contacts()
        suppressed = self.suppressed()
        # Human review is explicit. Publication alone is not confirmation of accuracy
        # and does not establish permission for commercial messages.
        reviewed = [p for p in people if p.review_status == 'confirmed' and p.email and
                    p.email.casefold() not in suppressed and not next(
                        (d.exclude for d in dealers if d.id == p.dealer_id), True)]
        files = {
            'dealerships': self.folder / 'dealerships.csv',
            'employees': self.folder / 'employees.csv',
            'general_contacts': self.folder / 'general_contacts.csv',
            'reviewed_contacts': self.folder / 'reviewed_business_contacts.csv',
            'scan_pages': self.folder / 'scan_pages.csv',
            'suppression': self.folder / 'suppression.csv',
            'run_log': self.folder / 'run_log.txt',
            'summary': self.folder / 'summary.json',
        }
        write_csv(files['dealerships'], dealers, Dealer)
        write_csv(files['employees'], people, Employee)
        write_csv(files['general_contacts'], contacts, GeneralContact)
        write_csv(files['reviewed_contacts'], reviewed, Employee)
        import csv
        pages = self.pages()
        with files['scan_pages'].open('w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=('dealer_id', 'page_url', 'status', 'people', 'found_utc'))
            writer.writeheader()
            writer.writerows([{key: row.get(key, '') for key in writer.fieldnames} for row in pages])
        with files['suppression'].open('w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(('email', 'reason'))
            writer.writerows(sorted(suppressed.items()))
        files['run_log'].write_text('\n'.join(self.history()) + '\n', encoding='utf-8')
        summary = {
            'generated_utc': now(), 'dealerships': len(dealers),
            'dealerships_with_websites': sum(bool(d.website) for d in dealers),
            'scanned_dealerships': sum(d.scan_status == 'scanned' for d in dealers),
            'employees': len(people), 'employees_with_public_email': sum(bool(p.email) for p in people),
            'reviewed_business_contacts': len(reviewed), 'general_inboxes': len(contacts),
            'suppressed_addresses': len(suppressed),
            'warning': 'Only publicly published business contacts; no guarantee of completeness, validity, or marketing consent.',
            'osm_attribution': '© OpenStreetMap contributors, ODbL 1.0',
        }
        files['summary'].write_text(json.dumps(summary, indent=2), encoding='utf-8')
        return files
