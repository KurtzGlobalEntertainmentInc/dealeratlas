#!/usr/bin/env python3
"""Discover and corroborate explicitly published dealership WORK emails.

Extends the legacy staff crawler with source-backed evidence, official
leadership/news pages, allowed PDF staff directories, verified group sites,
and optional index discovery. No guessed email patterns, private inboxes,
account logins, social-media access bypasses, or bulk SMTP validation.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import csv
import fcntl
import hashlib
import html
import io
import json
import os
import re
import sqlite3
import sys
import threading
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from core import (
    Dealer, Employee, PoliteFetcher, canonical_site, clean, create_session,
    extract_staff, find_emails, host, is_generic_email, is_person_name,
    normalize_email, safe_url, STAFF_TERMS, timestamp
)
from database import Repository, employee_identity
from intelligence_store import IntelligenceStore

BASE = Path.home() / "Documents" / "CentralFLDealerResearch"
FILENAME = "contact_evidence.csv"
BUSINESS_DIRECTORIES = {
    "dealerrater.com", "cars.com", "chamberofcommerce.com",
    "bbb.org", "floridachamber.com"
}
SOCIAL_OR_PRIVATE = {
    "linkedin.com", "facebook.com", "instagram.com", "x.com",
    "twitter.com", "tiktok.com", "threads.net", "youtube.com",
    "accounts.google.com", "login.microsoftonline.com"
}
PERSONAL_DOMAINS = {
    "gmail.com", "yahoo.com", "outlook.com", "hotmail.com",
    "aol.com", "icloud.com", "protonmail.com", "live.com", "msn.com",
    "me.com", "mail.com"
}
SUSPICIOUS_TLDS = {"comm", "con", "cmo", "cmn", "cim"}
INVENTORY_PATHS = ("/used-", "/new-", "/inventory", "/finance",
                   "/service/schedule", "/privacy", "/terms", "/login")
DISCOVERY_TERMS = (
    "staff", "team", "management", "leadership", "executive",
    "about", "press", "news", "blog", "community", "people",
    "our-story", "contact", "fleet", "commercial", "directory",
    "meet", "dealer-principal", "sales-manager", "service-manager"
)
IMPORTANT_PATHS = (
    "/staff.aspx", "/staff", "/staff/", "/about-us/staff/",
    "/dealership/staff.htm", "/dealership/staff.aspx", "/staff.htm",
    "/meet-our-team", "/meet-the-team", "/our-team",
    "/about-us", "/leadership", "/management", "/press-releases",
    "/news", "/blog", "/dealership/sales-staff.htm",
    "/dealership/service-staff.htm", "/fleet",
)
ROLE_RE = re.compile(
    r"(?i)\b(?:owner|dealer principal|president|vice[\s-]?president|"
    r"chief executive officer|ceo|cfo|general manager|general sales manager|"
    r"sales manager|sales director|internet sales manager|fleet manager|"
    r"parts manager|service manager|fixed operations director|"
    r"marketing director|director of operations|human resources manager|"
    r"business development manager|commercial sales manager)\b"
)
PUBLISHED_TYPES = {
    "first-party staff HTML", "first-party staff structured data",
    "first-party named context", "first-party PDF"
}

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def belongs_to(domain, scope):
    domain = domain.lower().removeprefix("www.")
    scope = scope.lower().removeprefix("www.")
    return bool(domain and scope and (domain == scope or domain.endswith("." + scope)))

def is_business_email(email):
    email = email.lower().strip()
    if not normalize_email(email) or is_generic_email(email):
        return False
    local, _, domain = email.partition("@")
    tld=domain.rsplit(".",1)[-1] if "." in domain else ""
    return bool(local and domain and tld not in SUSPICIOUS_TLDS
                and domain not in PERSONAL_DOMAINS
                and not belongs_to(domain, "example.org")
                and not belongs_to(domain, "example.net")
                and not belongs_to(domain, "example.com"))

def name_in_text(name, content):
    name = clean(name)
    normalized = clean(content)
    if not name or len(normalized) > 1200:
        return False
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", normalized, re.I) is not None

def ckey(*parts):
    return hashlib.sha256("\n".join(str(x or "").casefold().strip()
                     for x in parts).encode()).hexdigest()[:36]

class ContactStore:
    """Evidence in a separate SQLite table so rescans cannot erase findings."""
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "dealership_research.sqlite3"
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS contact_evidence(
                id TEXT PRIMARY KEY,
                dealer_id TEXT NOT NULL,
                dealership TEXT NOT NULL,
                name TEXT NOT NULL,
                title TEXT DEFAULT '',
                email TEXT NOT NULL,
                source_url TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                context TEXT DEFAULT '',
                confidence INTEGER NOT NULL,
                verification TEXT NOT NULL,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_contact_dealer ON contact_evidence(dealer_id);
            CREATE INDEX IF NOT EXISTS idx_contact_name ON contact_evidence(dealer_id,name);
            CREATE INDEX IF NOT EXISTS idx_contact_email ON contact_evidence(email);
            CREATE TABLE IF NOT EXISTS contact_source_audit(
                source_key TEXT PRIMARY KEY,
                dealer_id TEXT NOT NULL,
                page_url TEXT NOT NULL,
                source_type TEXT NOT NULL,
                scan_status TEXT NOT NULL,
                profiles_found INTEGER NOT NULL DEFAULT 0,
                emails_found INTEGER NOT NULL DEFAULT 0,
                last_checked TEXT NOT NULL
            );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=35)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=35000")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def insert(self, dealer, *, name, title, email, url, kind,
               context="", score=85, verification="needs review"):
        if not is_person_name(name) or not is_business_email(email):
            return False
        if not url.startswith(("https://", "http://")):
            return False
        eid = ckey(dealer.id, name, email, url)
        with self.connect() as db:
            old = db.execute("SELECT id FROM contact_evidence WHERE id=?", (eid,)).fetchone()
            db.execute("""
                INSERT INTO contact_evidence(
                    id,dealer_id,dealership,name,title,email,source_url,source_kind,
                    context,confidence,verification,first_seen,last_seen)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                   title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE title END,
                   context=excluded.context,
                   confidence=excluded.confidence,
                   last_seen=excluded.last_seen,
                   verification=CASE
                       WHEN verification IN ('confirmed','incorrect','do not contact')
                       THEN verification ELSE excluded.verification END
            """, (eid, dealer.id, dealer.name, name, title[:120], email,
                  url[:1500], kind, context[:500], score, verification, now(), now()))
        return old is None

    def audit(self, dealer_id, url, kind, state, found=0, emails=0):
        with self.connect() as db:
            db.execute("""
               INSERT INTO contact_source_audit(
                 source_key,dealer_id,page_url,source_type,scan_status,
                 profiles_found,emails_found,last_checked)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(source_key) DO UPDATE SET
                   scan_status=excluded.scan_status,
                   profiles_found=excluded.profiles_found,
                   emails_found=excluded.emails_found,
                   last_checked=excluded.last_checked
            """, (ckey(dealer_id,url), dealer_id, url[:1500], kind, state,
                  found, emails, now()))

    def rows(self, dealer_id=None):
        with self.connect() as db:
            if dealer_id:
                result=db.execute("""
                SELECT * FROM contact_evidence WHERE dealer_id=?
                ORDER BY confidence DESC,name""", (dealer_id,))
            else:
                result=db.execute("""
                SELECT * FROM contact_evidence ORDER BY confidence DESC,dealership,name""")
            return [dict(row) for row in result]

    def stats(self):
        with self.connect() as db:
            a=db.execute("""
              SELECT COUNT(*) AS total, COUNT(DISTINCT email) AS unique_emails,
                     COUNT(DISTINCT dealer_id) AS dealerships,
                     SUM(CASE WHEN verification IN ('published first-party','confirmed')
                     THEN 1 ELSE 0 END) AS verified_sources
              FROM contact_evidence""").fetchone()
            b=db.execute("""
              SELECT COUNT(*) AS total,
              SUM(CASE WHEN scan_status='scanned' THEN 1 ELSE 0 END) AS succeeded
              FROM contact_source_audit""").fetchone()
        return {**dict(a), "pages_attempted":b["total"],
                "pages_successful":b["succeeded"] or 0}

    def review(self, evidence_id, status):
        if status not in ("confirmed", "incorrect", "do not contact", "needs review"):
            raise ValueError("Invalid contact review status")
        with self.connect() as db:
            db.execute("UPDATE contact_evidence SET verification=? WHERE id=?",
                       (status, evidence_id))

    def enriched_staff(self, original, *, include_new=True, suppression=()):
        """Overlay only first-party, explicitly published work-email evidence."""
        original=list(original)
        # Previous legacy/test scans may include example.org/.net addresses.
        # Never expose those as real professional contacts.
        for person in original:
            if person.email and not is_business_email(person.email):
                if not is_generic_email(person.email):
                    person.email=""
                    person.email_status="not published / invalid source"
        bykey={(p.dealer_id,clean(p.name).casefold()): p for p in original}
        blocked={x.casefold() for x in suppression}
        for row in self.rows():
            if row["verification"] not in ("published first-party","confirmed"):
                continue
            if (row["confidence"]<90 and row["verification"]!="confirmed") or row["email"].casefold() in blocked:
                continue
            if not is_business_email(row["email"]):
                continue
            key=(row["dealer_id"],clean(row["name"]).casefold())
            if key in bykey:
                p=bykey[key]
                if p.review_status in ("incorrect","do not contact"):
                    continue
                if not p.email:
                    p.email=row["email"]
                    p.email_status="explicitly published professional email"
                    p.email_provenance=row["source_kind"]
                elif p.email.casefold()!=row["email"].casefold():
                    extras=[x for x in (p.other_emails or "").split(" | ") if x]
                    if row["email"] not in extras:
                        extras.append(row["email"])
                        p.other_emails=" | ".join(extras)
                sources=[x for x in (p.source_urls or "").split(" | ") if x]
                if row["source_url"] not in sources:
                    p.source_urls=" | ".join(sources+[row["source_url"]])
                if not p.title and row["title"]:
                    p.title=row["title"]
            elif include_new and row["title"]:
                p=Employee(row["dealership"],"", "",row["name"],row["title"],
                           row["email"],"explicitly published professional email",
                           row["source_url"],row["last_seen"],
                           id=employee_identity(row["dealer_id"],row["name"]),
                           dealer_id=row["dealer_id"],email_provenance=row["source_kind"])
                original.append(p)
                bykey[key]=p
        return original

    def export(self):
        result=self.rows()
        path=self.folder/FILENAME
        fields=("dealership","name","title","email","confidence","verification",
                "source_kind","source_url","context","first_seen","last_seen","dealer_id","id")
        with path.open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=fields)
            writer.writeheader()
            for row in result:
                writer.writerow({k: ("'"+str(row[k]) if isinstance(row[k],str)
                                 and row[k].startswith(("=","+","-","@")) else row[k])
                                 for k in fields})
        return path

def discover_links(page, current_url, root):
    """Prioritize public leadership/news/staff pages, not inventory or login."""
    soup=BeautifulSoup(page,"html.parser")
    scored={}
    for link in soup.select("a[href]")[:4000]:
        address=safe_url(link.get("href",""),root)
        if not address:
            continue
        path=urlparse(address).path.lower()
        if any(token in path for token in INVENTORY_PATHS):
            continue
        label=clean(link.get_text(" ",strip=True)).lower()
        if any(token in path for token in DISCOVERY_TERMS):
            scored[address]=max(scored.get(address,0),10)
        if any(token in label for token in ("meet our team","staff directory","our leadership",
                                            "management team","executive team","contact sales")):
            scored[address]=max(scored.get(address,0),18)
        if path.endswith(".pdf") and any(token in path+" "+label
                 for token in ("staff","directory","contact","leadership","management",
                               "newsletter","press","fleet","vendor","employee")):
            scored[address]=max(scored.get(address,0),9)
    return sorted(scored,key=lambda u:(-scored[u],u))[:90]

def known_name_attachments(soup,people):
    """Find one known employee + one explicit email in a compact local element."""
    indexed={clean(p.name).casefold(): p for p in people if is_person_name(p.name)}
    results=[]
    seen=set()
    for anchor in soup.select('a[href^="mailto:"], [data-email], [data-mail]')[:900]:
        address=anchor.get("href","")
        if address.startswith("mailto:"):
            address=address[7:].split("?",1)[0]
        else:
            address=anchor.get("data-email","") or anchor.get("data-mail","")
        linked=[x for x in normalize_email(address) if is_business_email(x)]
        node=anchor
        for _ in range(5):
            node=node.parent
            if node is None:break
            content=clean(node.get_text(" ",strip=True))
            if len(content)>520:break
            matches=[p for name,p in indexed.items() if name_in_text(name,content)]
            if len(matches)!=1:
                continue
            # When visible text conflicts with a mailto link, the printed
            # professional address takes priority. A malformed link (e.g.
            # .comm) is never accepted as evidence on its own.
            visible=[x for x in normalize_email(content) if is_business_email(x)]
            candidates=list(dict.fromkeys(visible)) if visible else linked
            if len(candidates)!=1:
                continue
            email=candidates[0]
            key=(matches[0].name,email)
            if key not in seen:
                title=matches[0].title
                results.append((matches[0].name,title,email,content[:340]))
                seen.add(key)
            break
    return results

def role_and_name_from_block(block):
    """Treat press release role-name snippets as candidates, not proof."""
    content=clean(block)
    # Require a named professional in an explicit leadership title + name phrase.
    pattern=re.compile(
      r"(?i)\b(?P<title>Dealer Principal|General Manager|General Sales Manager|"
      r"Sales Director|Service Manager|Parts Manager|Marketing Director|"
      r"Fleet Manager|Business Development Manager|President|Vice President|"
      r"Chief Executive Officer|CEO)\b"
      r"[\s:,\-–—]{1,9}"
      r"(?P<name>[A-Z][a-z'’\-]+(?:\s+[A-Z][a-z'’\-]+){1,3})"
    )
    m=pattern.search(content)
    if m and is_person_name(m.group("name")):
        return m.group("name"),m.group("title")
    return "",""

def discover_html_contacts(page, url, dealer, known, store, source_kind):
    soup=BeautifulSoup(page,"html.parser")
    first_party=source_kind in ("first-party","verified-group")
    if source_kind=="linked-business-directory":
        full=clean(soup.get_text(" ",strip=True))
        if not name_in_text(dealer.name,full[:30000]):
            return 0,0,0
    staff,new_inboxes=extract_staff(page,url,dealer)
    published=0
    found=0
    for person in staff:
        addresses=list(dict.fromkeys([x for x in
            [person.email]+(person.other_emails or "").split(" | ")
            if is_business_email(x)]))
        if not addresses:
            continue
        score=97 if source_kind=="first-party" else 84 if source_kind=="verified-group" else 68
        verification=("published first-party" if source_kind=="first-party"
                      else "needs review")
        # More than one address in a single card can be shared/team contact
        # information. Never auto-assign all of them to a single employee.
        if len(addresses)>1:
            score=min(score,72)
            verification="needs review"
        for email in addresses:
            if store.insert(dealer,name=person.name,title=person.title,email=email,
                    url=url,kind="first-party staff HTML" if source_kind=="first-party"
                    else source_kind+" staff HTML",
                    context="Explicit name, role and email in same published staff element",
                    score=score,verification=verification):
                found+=1
            published+=1
    seen={(p.name.casefold(),p.email.casefold()) for p in staff if p.email}
    for name,role,email,context in known_name_attachments(soup,known+staff):
        if (name.casefold(),email.casefold()) in seen:
            continue
        score=94 if source_kind=="first-party" else 82 if source_kind=="verified-group" else 65
        verification="published first-party" if source_kind=="first-party" else "needs review"
        if store.insert(dealer,name=name,title=role,email=email,url=url,
                kind="first-party named context" if source_kind=="first-party"
                else source_kind+" named context",context=context,score=score,
                verification=verification):
            found+=1
        published+=1
    # A press release may show new executive names and emails, but those
    # matches require manual review unless found in a named staff card.
    for node in soup.select("p, li, td, blockquote")[:2000]:
        content=clean(node.get_text(" ",strip=True))
        if not 20<=len(content)<=410:
            continue
        emails=[x for x in find_emails(node) if is_business_email(x)]
        if len(emails)!=1:
            continue
        name,title=role_and_name_from_block(content)
        if not name or (name.casefold(),emails[0].casefold()) in seen:
            continue
        if store.insert(dealer,name=name,title=title,email=emails[0],url=url,
                kind=source_kind+" leadership announcement",context=content[:300],
                score=78 if source_kind=="first-party" else 60,
                verification="needs review"):
            found+=1
        published+=1
    return len(staff),published,found

def extract_pdf_contacts(blob,url,dealer,known,store,source_kind):
    """Public PDF text only, no scans/OCR, max 12 pages and a 5MB file cap."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return 0,0,0
    if len(blob)>5_000_000:
        return 0,0,0
    try:
        reader=PdfReader(io.BytesIO(blob),strict=False)
        if reader.is_encrypted or len(reader.pages)>100:
            return 0,0,0
    except Exception:
        return 0,0,0
    pages=0
    seen=0
    created=0
    for page in reader.pages[:12]:
        try:extracted=page.extract_text() or ""
        except Exception:continue
        pages+=1
        lines=[clean(x) for x in extracted.splitlines() if clean(x)][:1600]
        for i,line in enumerate(lines):
            candidates=[x for x in normalize_email(line) if is_business_email(x)]
            if len(candidates)!=1:
                continue
            # Avoid associating one PDF address with a whole page of people:
            # name must occur on this line, prior line, or next line only.
            context=clean(" ".join(lines[max(0,i-1):i+2]))[:450]
            people=[p for p in known if name_in_text(p.name,context)]
            if len(people)==1:
                person=people[0]
                if store.insert(dealer,name=person.name,title=person.title,
                        email=candidates[0],url=url,
                        kind="first-party PDF" if source_kind=="first-party" else source_kind+" PDF",
                        context=context,score=90 if source_kind=="first-party" else 67,
                        verification="published first-party" if source_kind=="first-party"
                        else "needs review"):
                    created+=1
                seen+=1
    return pages,seen,created

def search_index(dealer,session,key,approved_hosts=(),budget=2):
    """Optional documented Brave Search API; index leads are not verified emails."""
    if not key or budget<=0:
        return []
    roots={host(dealer.website),*approved_hosts}
    output=[]
    queries=[
        f'site:{host(dealer.website)} ("staff" OR "meet our team" OR "contact")',
        f'"{dealer.name}" ("general manager" OR "dealer principal") email',
    ]
    for q in queries[:budget]:
        try:
            response=session.get("https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token":key,"Accept":"application/json"},
                params={"q":q,"count":12,"country":"us"},timeout=(8,20))
            if response.status_code!=200:continue
            for result in response.json().get("web",{}).get("results",[]):
                url=str(result.get("url",""))
                if host(url) in roots and url.startswith(("https://","http://")):
                    output.append(url)
        except Exception:
            continue
    return list(dict.fromkeys(output))

def dealer_sources(dealer,repo,store,profile,group,external_links,enable_external,submitted=()):
    """Each external host is a discrete, justified permission boundary."""
    official=canonical_site(dealer.website)
    if not official:
        return []
    result=[(official,official,"first-party")]
    if dealer.staff_url:
        url=safe_url(dealer.staff_url,official)
        if url:result.append((url,official,"first-party"))
    pages=repo.pages()
    for item in pages:
        if item.get("dealer_id")!=dealer.id:
            continue
        candidate=safe_url(item.get("page_url",""),official)
        if candidate and any(t in urlparse(candidate).path.casefold() for t in DISCOVERY_TERMS):
            result.append((candidate,official,"first-party"))
    for path in IMPORTANT_PATHS:
        result.append((urljoin(official,path.lstrip("/")),official,"first-party"))
    # Only treat group relationship as verified after a human/source confirms.
    status=str(profile.get("group_status","")).lower()
    if status.strip() in ("confirmed by reviewer", "confirmed by official source") and group.get("website"):
        group_site=canonical_site(group["website"])
        if group_site:
            for path in ("/staff","/about-us","/leadership","/meet-the-team","/news"):
                result.append((urljoin(group_site,path.lstrip("/")),group_site,"verified-group"))
    if enable_external:
        for row in external_links:
            if row.get("dealership","").casefold()!=dealer.name.casefold():
                continue
            u=row.get("source_url","")
            h=host(u)
            if any(belongs_to(h,blocked) for blocked in SOCIAL_OR_PRIVATE):
                continue
            if any(belongs_to(h,allowed) for allowed in BUSINESS_DIRECTORIES):
                site=canonical_site(u)
                if site:result.append((u,site,"linked-business-directory"))
    for row in submitted:
        if row.get("dealer_id")!=dealer.id:
            continue
        address=str(row.get("source_url","")).strip()
        source_host=host(address)
        if not address.startswith("https://") or not source_host:
            continue
        # Social platform links remain indexed for human review; this tool
        # never accesses an account or automated social site content.
        if any(belongs_to(source_host,d) for d in SOCIAL_OR_PRIVATE):
            continue
        site=canonical_site(address)
        if site:
            result.append((address,site,"submitted-public-source"))
    clean_rows={}
    for url,site,kind in result:
        safe=safe_url(url,site)
        if safe:clean_rows[(safe,kind)]=(safe,site,kind)
    return list(clean_rows.values())

def run(folder, *,limit=0, max_pages=16, delay=3.0,
        dealer_ids=(), external=False, pdf=False, brave_key="",
        search_budget=2, source_csv="", all_websites=False):
    repo=Repository(Path(folder))
    store=ContactStore(folder)
    intel=IntelligenceStore(folder)
    profiles={p["dealer_id"]:p for p in intel.profiles()}
    groups={g["name"]:g for g in intel.groups()}
    external_links=[]
    path=Path(folder)/"public_sources.csv"
    if path.exists():
        with path.open(newline="",encoding="utf-8-sig") as stream:
            external_links=list(csv.DictReader(stream))
    submitted=[]
    if source_csv:
        with Path(source_csv).open(newline="",encoding="utf-8-sig") as stream:
            submitted=list(csv.DictReader(stream))
        if len(submitted)>10000:
            raise ValueError("Source CSV exceeds 10,000 rows")
    dealers=[d for d in repo.dealers() if d.website and not d.exclude]
    if dealer_ids:
        ids=set(dealer_ids)
        dealers=[d for d in dealers if d.id in ids]
    elif not all_websites:
        dealers=[d for d in dealers if d.scan_status=="scanned"]
    dealers.sort(key=lambda d:(d.last_scanned or "",d.name),reverse=True)
    if limit:dealers=dealers[:limit]
    print(f"Researching {len(dealers)} dealerships; {max_pages} pages each;",flush=True)
    processed=0
    new_count=0
    with create_session() as session:
        stop=threading.Event()
        fetcher=PoliteFetcher(session,stop,max(2.5,delay),
                              lambda message:print("  "+str(message),flush=True))
        for i,dealer in enumerate(dealers,1):
            print(f"[{i}/{len(dealers)}] {dealer.name} | {dealer.website}",flush=True)
            known=repo.employees(dealer.id)
            profile=profiles.get(dealer.id,{})
            group=groups.get(profile.get("group_name",""),{})
            sources=dealer_sources(dealer,repo,store,profile,group,
                                   external_links,external,submitted)
            sources.extend((u,canonical_site(u),"first-party")
                           for u in search_index(dealer,session,brave_key,
                                                budget=search_budget)
                           if host(u)==host(dealer.website))
            queue=list(dict.fromkeys(sources))
            examined=set()
            pdf_count=0
            pages=0
            added=0
            while queue and pages<max_pages and not stop.is_set():
                url,site,kind=queue.pop(0)
                safe=safe_url(url,site)
                if not safe or (safe,kind) in examined:
                    continue
                examined.add((safe,kind))
                is_pdf=urlparse(safe).path.casefold().endswith(".pdf")
                if is_pdf and (not pdf or pdf_count>=3):continue
                response=fetcher.get(safe,site,
                                     max_bytes=5_000_000 if is_pdf else 2_000_000,
                                     allow_pdf=is_pdf)
                if not response:
                    store.audit(dealer.id,safe,kind,"unavailable or disallowed")
                    continue
                final,body=response
                pages+=1
                count=0
                published=0
                if is_pdf:
                    pdf_count+=1
                    count,published,new=extract_pdf_contacts(
                        body,final,dealer,known,store,kind)
                else:
                    page=body.decode("utf-8",errors="replace")
                    count,published,new=discover_html_contacts(
                        page,final,dealer,known,store,kind)
                    # Prioritize a small number of relevant public pages.
                    if kind in ("first-party","verified-group"):
                        for link in discover_links(page,final,site)[:20]:
                            if (link,kind) not in examined and (link,site,kind) not in queue:
                                queue.append((link,site,kind))
                added+=new
                store.audit(dealer.id,final,kind,"scanned",count,published)
            processed+=1
            new_count+=added
            print(f"  {pages} public pages, {pdf_count} PDFs, "
                  f"{added} new direct email evidence entries",flush=True)
            store.export()
    print("FINISHED",processed,"dealers; new evidence:",new_count,
          "total:",store.stats(),flush=True)
    return processed,new_count

def main():
    ap=argparse.ArgumentParser(description="Source-backed published dealership email research")
    ap.add_argument("--folder",default=str(BASE))
    ap.add_argument("--limit",type=int,default=0)
    ap.add_argument("--pages",type=int,default=18)
    ap.add_argument("--delay",type=float,default=3)
    ap.add_argument("--dealer-id",action="append",default=[])
    ap.add_argument("--linked-business-sources",action="store_true",
                    help="Check official-linked public dealer directories, never social logins")
    ap.add_argument("--pdf",action="store_true",
                    help="Check first-party public business-directory PDFs; needs pypdf")
    ap.add_argument("--all-websites",action="store_true",
                    help="Include every discovered public dealership website, not just previously scanned dealers")
    ap.add_argument("--source-csv",default="",
                    help="Manually supplied public source URLs, with dealer_id,source_url headers. "
                         "Third-party results always need review")
    ap.add_argument("--search-index",action="store_true",
                    help="Use Brave Search API (requires BRAVE_SEARCH_API_KEY)")
    args=ap.parse_args()
    if not 1<=args.pages<=100 or args.delay<2:
        ap.error("pages must be 1-100; delay >=2 seconds")
    lock_path=Path(args.folder)/"contact_discovery.lock"
    lock_path.parent.mkdir(parents=True,exist_ok=True)
    with lock_path.open("a+") as lockfile:
        try:
            fcntl.flock(lockfile.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("Public contact discovery is already running. "
                  "The GUI will show each saved result as it arrives.",flush=True)
            return 0
        try:
            run(args.folder,limit=args.limit,max_pages=args.pages,delay=args.delay,
                dealer_ids=args.dealer_id,external=args.linked_business_sources,
                pdf=args.pdf,brave_key=(os.getenv("BRAVE_SEARCH_API_KEY","")
                        if args.search_index else ""),source_csv=args.source_csv,
                all_websites=args.all_websites)
        except KeyboardInterrupt:
            print("Interrupted. Previously saved source evidence remains intact.",flush=True)
            return 130
        except Exception as error:
            print("Public contact research failed:",str(error),file=sys.stderr)
            return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
