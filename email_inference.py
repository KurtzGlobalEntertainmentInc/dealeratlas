"""Dealer Atlas professional email pattern inference.

All generated addresses are hypotheses ONLY. Never treat a guessed mailbox as
deliverable, verified, published, or permission to contact someone. Never send
SMTP probes or mail; no external validation calls.
"""
from __future__ import annotations
import hashlib
import re
import sqlite3
import unicodedata
from collections import defaultdict, Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from contact_discovery import ContactStore, is_business_email
from database import Repository
from core import clean, is_person_name

PATTERNS = (
    "first.last", "first_last", "first-last", "flast",
    "firstl", "firstlast", "lastfirst", "last.first",
    "first", "last", "f.last"
)
LIMIT_SUGGESTIONS_PER_PERSON = 2


def norm_token(s):
    normalized=unicodedata.normalize("NFKD",str(s))
    plain="".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub("[^a-z0-9]","",plain.casefold())


def person_parts(name):
    words=[norm_token(x) for x in clean(name).split()]
    words=[x for x in words if x]
    if len(words)>=3 and words[-1] in ("jr","sr","ii","iii","iv"):
        words.pop()
    if len(words)<2:
        return None
    return words[0],words[-1]


def local_for(name,pattern):
    parts=person_parts(name)
    if not parts:return ""
    first,last=parts
    if not first or not last:return ""
    return {
        "first.last":first+"."+last,
        "first_last":first+"_"+last,
        "first-last":first+"-"+last,
        "flast":first[0]+last,
        "firstl":first+last[0],
        "firstlast":first+last,
        "lastfirst":last+first,
        "last.first":last+"."+first,
        "first":first,
        "last":last,
        "f.last":first[0]+"."+last,
    }.get(pattern,"")


def valid_donor(p,blocked):
    email=(p.email or "").casefold().strip()
    return (bool(email) and email not in blocked and is_business_email(email)
            and p.review_status not in ("incorrect","do not contact")
            and is_person_name(p.name)
            and email.count("@")==1)


def infer_for_dealer(dealer,employees,suppressed=()):
    """Supports same-dealer exact published donors only; no guessed domains."""
    blocked={x.casefold() for x in suppressed}
    donors=[p for p in employees if p.dealer_id==dealer.id and valid_donor(p,blocked)]
    targets=[p for p in employees if p.dealer_id==dealer.id
             and not p.email and is_person_name(p.name)
             and p.review_status not in ("incorrect","do not contact")]
    by_domain=defaultdict(list)
    for p in donors:
        domain=p.email.casefold().split("@",1)[1]
        by_domain[domain].append(p)
    candidates=[]
    for domain,known in by_domain.items():
        # Do not infer on personal/free-mail or test domains.
        if not is_business_email("employee@"+domain):
            continue
        counts=Counter()
        evidence={}
        for p in known:
            local=p.email.casefold().split("@",1)[0]
            hits=[pattern for pattern in PATTERNS if local_for(p.name,pattern)==local]
            for pattern in hits:
                counts[pattern]+=1
                evidence.setdefault(pattern,[]).append(
                    {"name":p.name,"email":p.email,"source":p.source_urls.split(" | ")[0]}
                )
        if not counts:
            continue
        # A single known address can support several plausible patterns.
        # Limit both suggested patterns and their confidence.
        best=counts.most_common()
        selected=best[:2]
        known_in_domain=len(known)
        reserved={p.email.casefold() for p in known}
        for target in targets:
            options=[]
            for pattern,support in selected:
                local=local_for(target.name,pattern)
                if not local:continue
                guess=local+"@"+domain
                if guess in blocked or guess in reserved or not is_business_email(guess):
                    continue
                strength=support/max(1,known_in_domain)
                if support==1:
                    confidence=35
                    label="Low"
                elif support==2:
                    confidence=min(65,round(45+20*strength))
                    label="Medium" if strength>=0.66 else "Low"
                else:
                    confidence=min(88,round(53+35*strength))
                    label=("High" if support>=4 and strength>=.8 else
                           "Medium" if strength>=.6 else "Low")
                options.append({
                    "dealer_id":dealer.id,"dealership":dealer.name,
                    "name":target.name,"title":target.title,
                    "email":guess,"pattern":pattern,"domain":domain,
                    "support":support,"donors":known_in_domain,
                    "confidence":confidence,"confidence_label":label,
                    "status":"PREDICTED — NOT VERIFIED",
                    "donor_evidence":evidence[pattern][:5],
                })
            candidates.extend(options[:LIMIT_SUGGESTIONS_PER_PERSON])
    # Some dealerships use first-name-only patterns. If two different known
    # employees map to the same address, neither assignment can be treated as
    # uniquely attributable; suppress both hypotheses.
    names_by_email=defaultdict(set)
    for candidate in candidates:
        names_by_email[candidate["email"]].add(candidate["name"].casefold())
    return [candidate for candidate in candidates
            if len(names_by_email[candidate["email"]])==1]


class EmailInference:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.path=self.folder/"dealership_research.sqlite3"
        self.init()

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

    def init(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS email_inference (
                    id TEXT PRIMARY KEY,
                    dealer_id TEXT NOT NULL,
                    dealership TEXT NOT NULL,
                    name TEXT NOT NULL,
                    title TEXT DEFAULT '',
                    inferred_email TEXT NOT NULL,
                    pattern TEXT NOT NULL,
                    support INTEGER NOT NULL,
                    donors INTEGER NOT NULL,
                    confidence INTEGER NOT NULL,
                    confidence_label TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'PREDICTED — NOT VERIFIED',
                    donor_evidence TEXT NOT NULL,
                    calculated_utc TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_email_inference_dealer
                    ON email_inference(dealer_id);
            """)

    def rebuild(self):
        import json
        repo=Repository(self.folder)
        contacts=ContactStore(self.folder)
        dealers=[d for d in repo.dealers() if not d.exclude]
        active_ids={d.id for d in dealers}
        people=[p for p in contacts.enriched_staff(repo.employees(),
                   suppression=repo.suppressed()) if p.dealer_id in active_ids]
        bydealer=defaultdict(list)
        for p in people:bydealer[p.dealer_id].append(p)
        suggestions=[]
        for d in dealers:
            suggestions.extend(infer_for_dealer(d,bydealer[d.id],repo.suppressed()))
        now=datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.connect() as db:
            db.execute("DELETE FROM email_inference")
            for row in suggestions:
                key=hashlib.sha256((row["dealer_id"]+"|"+row["name"].casefold()
                    +"|"+row["email"]).encode()).hexdigest()[:28]
                db.execute("""
                    INSERT INTO email_inference(
                    id,dealer_id,dealership,name,title,inferred_email,pattern,
                    support,donors,confidence,confidence_label,status,
                    donor_evidence,calculated_utc)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,(key,row["dealer_id"],row["dealership"],row["name"],row["title"],
                     row["email"],row["pattern"],row["support"],row["donors"],
                     row["confidence"],row["confidence_label"],row["status"],
                     json.dumps(row["donor_evidence"]),now))
        return {"candidates":len(suggestions),
                "dealerships":len({x["dealer_id"] for x in suggestions}),
                "donor_dealerships":sum(bool(
                    [p for p in bydealer[d.id] if p.email]) for d in dealers)}

    def candidates(self,dealer_id=None):
        import json
        with self.connect() as db:
            if dealer_id:
                rows=db.execute(
                    "SELECT * FROM email_inference WHERE dealer_id=? "
                    "ORDER BY confidence DESC,name",(dealer_id,))
            else:
                rows=db.execute(
                    "SELECT * FROM email_inference "
                    "ORDER BY dealership,confidence DESC,name")
            result=[dict(r) for r in rows]
        for row in result:
            row["email"]=row.pop("inferred_email")
            row["source_kind"]="Pattern inference (unverified)"
            row["source_urls"]=""
            row["review_status"]=row["status"]
            row["donor_evidence"]=json.loads(row["donor_evidence"])
        return result


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description="Compute explicitly labeled professional email pattern guesses")
    p.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    args=p.parse_args()
    result=EmailInference(args.folder).rebuild()
    print(result)
