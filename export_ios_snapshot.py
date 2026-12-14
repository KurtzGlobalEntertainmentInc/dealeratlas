"""Export a deliberately limited, public-research-only iOS snapshot."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from local_api import ResearchAPI

def text(value, limit=500):
    return None if value is None else str(value)[:limit]

def export(folder):
    api = ResearchAPI(folder)
    dealers, inventory = [], []
    seen_dealers, seen_inventory = set(), set()
    # Existing read API caps each query at 100. This is a bounded initial
    # export, not a complete statewide directory or inventory transfer.
    for row in api.route("/v1/dealers?limit=100")["items"]:
        ident = text(row.get("id"))
        if not ident or ident in seen_dealers:
            continue
        seen_dealers.add(ident)
        dealers.append(dict(id=ident, **{k:text(row.get(k)) for k in
            ("name","city","county","brand","public_source","review_status")}))
        dealers[-1]["name"] = dealers[-1]["name"] or "Unnamed dealership"
    for condition in ("new", "used", "certified"):
        for row in api.route("/v1/inventory?limit=100&condition="+condition)["items"]:
            ident = text(row.get("id"))
            if not ident or ident in seen_inventory:
                continue
            seen_inventory.add(ident)
            try:
                year = int(row["year"])
            except (TypeError, ValueError, KeyError):
                year = None
            try:
                import math
                price = float(row["price"])
                if not math.isfinite(price) or price < 0:
                    price = None
            except (TypeError, ValueError, KeyError):
                price = None
            inventory.append(dict(id=ident, year=year, price=price, **{
                k:text(row.get(k)) for k in ("dealership","make","model","condition",
                "listing_url","last_seen_utc")}))
    return dict(schema_version=1, exported_utc=datetime.now(timezone.utc).isoformat(),
                dealers=dealers, inventory=inventory)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    # Exclusive creation prevents accidentally overwriting the research database.
    with open(args.output, "x", encoding="utf-8") as stream:
        json.dump(export(args.folder), stream, ensure_ascii=False, allow_nan=False)
