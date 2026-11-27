"""Hold-out validation of dealer email naming patterns against published addresses.

This evaluates whether a candidate-generation pattern reproduces an already
published address *when the target employee's known email is hidden*.
It does NOT verify that any newly inferred mailbox exists, is deliverable,
or may lawfully be contacted.
"""
from __future__ import annotations
import argparse
import copy
import json
import statistics
from collections import defaultdict,Counter
from datetime import datetime,timezone
from pathlib import Path

from core import is_person_name
from database import Repository
from contact_discovery import ContactStore,is_business_email
from email_inference import infer_for_dealer


def validate(folder):
    folder=Path(folder).expanduser().resolve()
    repo=Repository(folder)
    store=ContactStore(folder)
    blocked={x.casefold() for x in repo.suppressed()}
    people=store.enriched_staff(repo.employees(),suppression=blocked)
    valid_dealers={d.id:d for d in repo.dealers() if not d.exclude}
    bydealer=defaultdict(list)
    for p in people:
        if p.dealer_id not in valid_dealers:
            continue
        if not (p.email and p.email.casefold() not in blocked
                and is_business_email(p.email) and is_person_name(p.name)
                and p.review_status not in ("incorrect","do not contact")):
            continue
        bydealer[p.dealer_id].append(p)
    evaluated=0
    predicted=0
    hit_first=0
    hit_top2=0
    groups=Counter()
    bins=defaultdict(lambda:{"guesses":0,"top1_match":0})
    by_dealer={}
    for dealer_id,donors in bydealer.items():
        dealer=valid_dealers[dealer_id]
        email_occurrences=Counter(p.email.casefold() for p in donors)
        donors=[p for p in donors if email_occurrences[p.email.casefold()]==1]
        result={"published_unique":len(donors),"eligible":0,"suggested":0,
                "top1_matches":0,"top2_matches":0}
        for target in donors:
            others=[p for p in donors if p is not target]
            if not others:
                continue
            hidden=copy.copy(target)
            hidden.email=""
            # A donor of the same address is not allowed to remain in the pool.
            guesses=infer_for_dealer(dealer,others+[hidden],suppressed=blocked)
            matches=[x for x in guesses if
                    x["name"].casefold()==target.name.casefold()]
            evaluated+=1
            result["eligible"]+=1
            if not matches:
                continue
            predicted+=1
            result["suggested"]+=1
            top=matches[0]["email"].casefold()==target.email.casefold()
            any_match=any(x["email"].casefold()==target.email.casefold()
                          for x in matches[:2])
            hit_first+=bool(top);hit_top2+=bool(any_match)
            result["top1_matches"]+=bool(top)
            result["top2_matches"]+=bool(any_match)
            bucket=matches[0]["confidence_label"]
            bins[bucket]["guesses"]+=1
            bins[bucket]["top1_match"]+=bool(top)
        by_dealer[dealer.name]=result
    return {
       "method":"Leave-one-employee-out on known published professional addresses",
       "published_unique_addresses":sum(x["published_unique"] for x in by_dealer.values()),
       "eligible_with_other_public_donors":evaluated,
       "received_at_least_one_prediction":predicted,
       "prediction_coverage_pct":round(100*predicted/max(1,evaluated),1),
       "top_one_pattern_reproduced_pct":round(100*hit_first/max(1,predicted),1),
       "top_two_reproduced_pct":round(100*hit_top2/max(1,predicted),1),
       "confidence_buckets":dict(bins),
       "tested_dealerships":len(by_dealer),
       "by_dealership":by_dealer,
       "generated_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
       "limitations":[
           "Tests reproduction of already published addresses, not the existence of predicted mailboxes.",
           "Predicted email existence/deliverability cannot be inferred from these rates.",
           "A small number of dealership domains and uneven sample sizes may bias the result.",
           "Names may contain preferred spellings, suffixes, aliases, or exceptions to an email convention.",
           "No generated candidate is sent email, probed via SMTP, or promoted to verified automatically.",
       ],
    }


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    args=parser.parse_args()
    result=validate(args.folder)
    path=Path(args.folder)/"email_pattern_validation.json"
    path.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
