#!/usr/bin/env python3
"""Public used-vehicle inventory collection for Central Florida dealerships.

Data sources:
- Official dealership inventory and vehicle-detail pages permitted by robots.txt
- Car/Vehicle/Product JSON-LD and other explicitly public structured data
- Limited HTML inventory cards and embedded public JSON used by the website
- Optional dealer-provided CSV via the GUI (separate import route)

This crawler does not defeat access controls, scrape private feeds, infer sales,
or make email-address guesses. Unavailable websites remain marked unverified.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import PoliteFetcher, canonical_site, create_session, host, safe_url, timestamp
from database import Repository
from inventory_store import InventoryStore, clean_vin, first_str, integer

VIN_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Za-z0-9])", re.I)
YEAR_PATTERN = re.compile(r"\b(19[8-9]\d|20[0-4]\d)\b")
VEHICLE_RE = re.compile(r"(?i)\b(used|pre[-\s]?owned|preowned|certified|preownedinventory|usedcars|usedvehicles|usedinventory|pre-owned-inventory)\b")
USED_PATH = re.compile(r"(?i)(?:/|^)(?:used|pre[-_]?owned|certified|used[-_]?inventory|used[-_]?vehicles|used[-_]?cars|preowned[-_]?(?:cars|vehicles|inventory)?)(?:/|[-_.?]|$)")
NEW_PATH = re.compile(r"(?i)(?:/|^)(?:new[-_]?inventory|new[-_]?vehicles|new[-_]?cars|new)(?:/|[-_.?]|$)")
INVENTORY_PATHS = (
    "/used-inventory/index.htm",
    "/used-inventory/",
    "/used-vehicles/",
    "/used-cars/",
    "/inventory/used/",
    "/pre-owned-inventory/",
    "/certified-pre-owned/",
    "/certified-inventory/",
    "/preowned/",
    "/inventory/pre-owned/",
)
COMMON_BRANDS = (
    "Acura","Alfa Romeo","Audi","Bentley","BMW","Buick","Cadillac","Chevrolet",
    "Chrysler","Dodge","Fiat","Ford","Genesis","GMC","Honda","Hyundai",
    "Infiniti","Jaguar","Jeep","Kia","Land Rover","Lexus","Lincoln",
    "Maserati","Mazda","Mercedes-Benz","MINI","Mitsubishi","Nissan",
    "Polestar","Porsche","Ram","Rivian","Subaru","Tesla","Toyota",
    "Volkswagen","Volvo",
)


def is_used_context(value):
    return bool(USED_PATH.search(urlparse(value).path) or
                VEHICLE_RE.search(urlparse(value).path.replace("_","-")))


def tidy(v):
    return " ".join(str(v or "").split()).strip()


def value(d, *keys):
    if not isinstance(d, dict):
        return None
    for key in keys:
        if key in d and d[key] not in (None, "", [], {}):
            return d[key]
    return None


def walk(data, cap=12000):
    stack=[data]
    number=0
    while stack and number<cap:
        node=stack.pop()
        number+=1
        if isinstance(node,dict):
            yield node
            for elem in node.values():
                if isinstance(elem,(list,dict)):
                    stack.append(elem)
        elif isinstance(node,list):
            for elem in reversed(node):
                if isinstance(elem,(list,dict)):
                    stack.append(elem)


def text_of(v):
    if isinstance(v,str):
        return tidy(v)
    if isinstance(v,dict):
        return text_of(value(v,"name","value","@value"))
    if isinstance(v,list):
        return text_of(v[0]) if v else ""
    return tidy(v)


def year_from(obj, title):
    raw = value(obj,"vehicleModelDate","modelDate","modelYear","year","productionDate","dateVehicleFirstRegistered")
    year=integer(raw,1980,datetime.now().year+2)
    if year:
        return year
    match=YEAR_PATTERN.search(text_of(raw) or title)
    return int(match.group(0)) if match else None


def make_model_from_text(name):
    name=tidy(name)
    match=YEAR_PATTERN.search(name)
    if match:
        name=name[match.end():].strip(" -—:")
    if not name:
        return "",""
    for brand in sorted(COMMON_BRANDS,key=len,reverse=True):
        if name.lower().startswith(brand.lower()+" "):
            return brand,tidy(name[len(brand):].split(" - ")[0].split(" | ")[0])
    return "",""


def mileage(v):
    if isinstance(v,dict):
        v=value(v,"value","@value","miles")
    return integer(v,0,2500000)


def scalar_price(v):
    if isinstance(v,dict):
        v=value(v,"price","value","lowPrice")
    if isinstance(v,list):
        return scalar_price(v[0]) if v else None
    return integer(v,1,10000000)


def image_url(v):
    if isinstance(v,list):
        return image_url(v[0]) if v else ""
    if isinstance(v,dict):
        return text_of(value(v,"url","contentUrl"))
    return text_of(v)


def used_status(obj, page_url):
    condition=text_of(value(obj,"itemCondition","condition","vehicleCondition","inventoryType","newUsed","new_used","type")).lower()
    offers=value(obj,"offers","offer")
    if isinstance(offers,list):
        offers=offers[0] if offers else {}
    if isinstance(offers,dict):
        condition+=" "+text_of(value(offers,"itemCondition","vehicleCondition")).lower()
    if "newcondition" in condition or re.search(r"\bnew\b",condition) or condition.strip() in ("n","new"):
        return "new"
    if "certified" in condition or "cpo" in condition:
        return "certified"
    if "usedcondition" in condition or "used" in condition or "preowned" in condition:
        return "used"
    if NEW_PATH.search(urlparse(page_url).path):
        return "new"
    if is_used_context(page_url):
        return "used"
    return ""


def offer_status(obj):
    offers=value(obj,"offers","offer")
    if isinstance(offers,list):
        offers=offers[0] if offers else {}
    if not isinstance(offers,dict):
        offers={}
    return (
        scalar_price(value(offers,"price","lowPrice") or value(obj,"price","sellingPrice","InternetPrice")),
        text_of(value(offers,"availability") or value(obj,"availability")) or "unknown",
        offers,
    )


def normalize_vehicle(obj, page_url, site, structured=True, include_new=False):
    if not isinstance(obj,dict):
        return None
    types=value(obj,"@type","type")
    type_list=[types] if isinstance(types,str) else (types or [])
    type_names=[str(x).split("/")[-1].casefold() for x in type_list]
    has_vehicle_type=any(x in ("car","vehicle","product","motorvehicle","automobile") for x in type_names)
    vin=clean_vin(value(obj,"vehicleIdentificationNumber","vin","VIN","vehicleVin","vehicle_vin"))
    stock=text_of(value(obj,"sku","stockNumber","stock_number","stockNo","stock"))
    year=year_from(obj,text_of(value(obj,"name","title","description")))
    make=text_of(value(obj,"brand","manufacturer","make","Make","vehicleMake"))
    model=text_of(value(obj,"model","Model","vehicleModel"))
    title=text_of(value(obj,"name","title","vehicleName"))
    parse_make, parse_model=make_model_from_text(title)
    make=make or parse_make
    model=model or parse_model
    if not vin and not stock and not has_vehicle_type:
        return None
    if not year or not make or not model:
        return None
    # The default used crawl excludes new vehicles. The opt-in new inventory
    # path requires explicitly new condition or a clearly new-inventory URL.
    condition=used_status(obj,page_url)
    if not condition or (condition=="new") != include_new:
        return None
    price,availability,offer=offer_status(obj)
    url=text_of(value(obj,"url","vehicleUrl","vdp_url","vdpUrl","link") or value(offer,"url"))
    if not url:
        url=page_url
    url=urljoin(page_url,url)
    if host(url)!=host(site) and host(url).removeprefix("www.")!=host(site).removeprefix("www."):
        # A dealer's own listing link is required to avoid cross-store duplication.
        url=page_url
    if not url.startswith(("http://","https://")):
        return None
    # Explicitly certified listing URL is evidence of dealer-advertised certification.
    # It does NOT establish manufacturer-backed CPO warranty on its own.
    if re.search(r"(?i)(?:/|[-_])certified(?:[-_/]|$)|(?:/|[-_])cpo(?:[-_/]|$)",
                 urlparse(url).path):
        condition="certified"
    media=image_url(value(obj,"image","images","photo","photoUrl","primaryImage"))
    return {
        "year":year, "make":make,"model":model,"trim":text_of(
            value(obj,"trim","vehicleConfiguration","variant","trimLevel"))[:110],
        "vin":vin,"stock":stock,"price":price,
        "msrp":scalar_price(value(obj,"msrp","manufacturerSuggestedRetailPrice","listPrice")),
        "mileage":mileage(value(obj,"mileageFromOdometer","mileage","odometer","miles")),
        "exterior_color":text_of(value(obj,"color","vehicleExteriorColor","exteriorColor"))[:80],
        "fuel":text_of(value(obj,"fuelType","fuel"))[:65],
        "transmission":text_of(value(obj,"vehicleTransmission","transmission"))[:85],
        "condition":condition,"availability":availability,
        "listing_url":url,"image_url":media,
        "source_type":"official vehicle JSON-LD" if structured else "official embedded inventory JSON",
    }


def parse_json_content(page, url, site, include_new=False):
    soup=BeautifulSoup(page,"html.parser")
    found=[]
    sources=[
        x for x in soup.select("script[type='application/ld+json']")[:70]
    ]
    for script in sources:
        text=script.string or script.get_text() or ""
        if len(text)>2_500_000:
            continue
        try:
            data=json.loads(text)
        except (ValueError,TypeError):
            continue
        for item in walk(data):
            vehicle=normalize_vehicle(item,url,site,True,include_new=include_new)
            if vehicle:
                found.append(vehicle)
    # JSON blobs explicitly embedded in public dealership pages (no API probing).
    for script in soup.select("script[type='application/json'], script#__NEXT_DATA__")[:12]:
        text=script.string or script.get_text() or ""
        if len(text)>2_500_000:
            continue
        try:
            data=json.loads(text)
        except (ValueError,TypeError):
            continue
        for item in walk(data):
            vehicle=normalize_vehicle(item,url,site,False,include_new=include_new)
            if vehicle:
                found.append(vehicle)
    return found


def parse_cards(page,url,site,include_new=False):
    """Conservative fallback: inventory cards need an explicit VIN or stock and year."""
    if not (NEW_PATH.search(urlparse(url).path) if include_new else is_used_context(url)):
        return []
    soup=BeautifulSoup(page,"html.parser")
    rows=[]
    selector=(
        "[data-vin], [data-stock], [data-stock-number],"
        "[class*='vehicle-card'],[class*='vehicleCard'],"
        "[class*='inventory-card'],[class*='inventoryItem'],"
        "[class*='srpVehicle'],[class*='vehicle-tile']"
    )
    for card in soup.select(selector)[:1000]:
        if card.find_parent(attrs={"data-vin":True}) is not None:
            continue
        label=tidy(card.get_text(" ",strip=True))
        if len(label)>1250 or len(label)<8:
            continue
        vins=VIN_PATTERN.findall(" ".join((
            tidy(card.get("data-vin","")),label,
            " ".join(a.get("href","") for a in card.select("a[href]")[:3])
        )))
        vin=clean_vin(vins[0]) if vins else ""
        stock=tidy(card.get("data-stock") or card.get("data-stock-number") or "")
        if not vin and not stock:
            continue
        year_match=YEAR_PATTERN.search(label)
        if not year_match:
            continue
        year=int(year_match.group(0))
        make,model=make_model_from_text(label[year_match.start():])
        if not make or not model:
            continue
        # stop model at trim/feature/price markers without inventing trims
        model=" ".join(model.split()[:3])
        href=""
        for a in card.select("a[href]"):
            v=urljoin(url,a["href"])
            if host(v)==host(site) or host(v).removeprefix("www.")==host(site).removeprefix("www."):
                href=v
                if v!=url:
                    break
        price=None
        if price_match:=re.search(r"\$\s*([\d,]{4,10})",label):
            price=integer(price_match.group(1),1000,10000000)
        miles=None
        if miles_match:=re.search(r"([\d,]{1,8})\s*(?:mi|miles)\b",label,re.I):
            miles=integer(miles_match.group(1),0,2500000)
        rows.append({
            "vin":vin,"stock":stock,"year":year,"make":make,"model":model,
            "price":price,"mileage":miles,
            "condition":("new" if include_new else
                "certified" if re.search(
                r"(?i)(?:/|[-_])certified(?:[-_/]|$)|(?:/|[-_])cpo(?:[-_/]|$)",
                urlparse(href or url).path) else "used"),
            "listing_url":href or url,
            "source_type":"official public inventory card",
        })
    return rows


def extract_new_vehicles(page,url,site):
    """New stock only; intentionally separate from used/CPO price signals."""
    combined=parse_json_content(page,url,site,include_new=True)
    combined+=parse_cards(page,url,site,include_new=True)
    unique={}
    for item in combined:
        key=item.get("vin") or (item.get("stock") or "")+"|"+item.get("listing_url","")
        if not key:
            continue
        if item.get("condition")!="new":
            continue
        old=unique.get(key)
        if old is None or sum(bool(x) for x in item.values())>sum(bool(x) for x in old.values()):
            unique[key]=item
    return list(unique.values())


def extract_used_vehicles(page,url,site):
    combined=parse_json_content(page,url,site)+parse_cards(page,url,site)
    unique={}
    for item in combined:
        key=item.get("vin") or (item.get("stock") or "") + "|" + item.get("listing_url","")
        if not key:
            continue
        # Prefer a richer JSON-LD record to a bare HTML card.
        old=unique.get(key)
        if old is None or sum(bool(x) for x in item.values())>sum(bool(x) for x in old.values()):
            unique[key]=item
    return list(unique.values())


def discover_inventory_links(html,url,site):
    soup=BeautifulSoup(html,"html.parser")
    scored={}
    for a in soup.select("a[href]")[:12000]:
        value=safe_url(a.get("href",""),site)
        if not value:
            continue
        p=urlparse(value).path.lower()
        if any(t in p for t in ("/finance","/service/","/parts/","/cart","/privacy","/terms","/login")):
            continue
        label=tidy(a.get_text(" ",strip=True)).lower()[:140]
        score=0
        if is_used_context(value):
            score=12
        if any(t in label for t in ("used inventory","pre-owned inventory","shop used","certified pre-owned","used vehicles","used cars")):
            score+=9
        if "used" in p and ("detail" in p or "vdp" in p or "vehicle" in p):
            score+=5
        if NEW_PATH.search(p) and not is_used_context(value):
            continue
        if score:
            scored[value]=max(score,scored.get(value,0))
    return sorted(scored,key=lambda x:(-scored[x],x))[:140]


def scan_one(dealer,fetcher,repo,max_pages,quick=False):
    site=canonical_site(dealer.website)
    if not site:
        repo.record_scan(dealer,"missing website",0,0)
        return 0,0
    pages=[site]
    visited=set()
    found={}
    htmls=0
    scanned_used=False
    for u in INVENTORY_PATHS:
        pages.append(urljoin(site,u.lstrip("/")))
    while pages and htmls<max_pages and not fetcher.stop.is_set():
        url=pages.pop(0)
        url=safe_url(url,site)
        if not url or url in visited:
            continue
        visited.add(url)
        result=fetcher.get(url,site)
        if not result:
            continue
        link,body=result
        if not body or len(body)>2_000_000:
            continue
        try:
            document=body.decode("utf-8",errors="replace")
            vehicles=extract_used_vehicles(document,link,site)
            for item in vehicles:
                key=item.get("vin") or item.get("stock") or item.get("listing_url")
                if key:
                    found[key]=item
            htmls+=1
            if is_used_context(link):
                scanned_used=True
            if not quick:
                paths=discover_inventory_links(document,link,site)
                pages.extend(p for p in paths if p not in visited and p not in pages)
        except Exception as exc:
            print(f"  Parse error {link}: {str(exc)[:160]}",flush=True)
    count=repo.ingest(dealer,found.values()) if found else 0
    state=("indexed used inventory" if count else
           "pages accessible, no parseable used listings" if htmls else
           "blocked or inaccessible")
    repo.record_scan(dealer,state,htmls,count,
                     f"Permitted HTML pages read={htmls}; used page={'yes' if scanned_used else 'no'}")
    return htmls,count


def main(argv=None):
    parser=argparse.ArgumentParser(description="Public used vehicle inventory research")
    parser.add_argument("--folder",default=str(Path.home()/"Documents"/"CentralFLDealerResearch"))
    parser.add_argument("--limit",type=int,default=0)
    parser.add_argument("--dealer-id",action="append",default=[])
    parser.add_argument("--pages-per-dealer",type=int,default=15)
    parser.add_argument("--delay",type=float,default=3.0)
    parser.add_argument("--skip-recent-hours",type=int,default=6)
    parser.add_argument("--quick",action="store_true",help="Do not recursively browse inventory listings")
    args=parser.parse_args(argv)
    if not 1<=args.pages_per_dealer<=100 or not 2<=args.delay<=90:
        parser.error("pages-per-dealer must be 1-100 and delay >=2 seconds")
    inventory=InventoryStore(args.folder)
    dealers=Repository(Path(args.folder)).dealers()
    dealers=[d for d in dealers if d.website and not d.exclude
             and d.discovery_status!="excluded: not new-car"]
    if args.dealer_id:
        ids=set(args.dealer_id)
        dealers=[d for d in dealers if d.id in ids]
    else:
        franchise_status={
            "confirmed new-car dealer","confirmed by supplied seed",
            "franchised-brand candidate: verify",
            "search-index franchise candidate: verify",
            "new inventory linked on website: verify"
        }
        dealers=[d for d in dealers if
                 d.review_status=="confirmed new-car" or
                 d.discovery_status in franchise_status]
    if args.skip_recent_hours:
        checks={x["dealer_id"]:x for x in inventory.scan_status()}
        cutoff=datetime.now(timezone.utc).timestamp()-args.skip_recent_hours*3600
        dealers=[d for d in dealers if d.id not in checks or
                 datetime.fromisoformat(checks[d.id]["last_check_utc"]).timestamp()<cutoff]
    # Recently scanned inventory sources with explicit inventory are prioritized
    # in a refresh-only request; new sites are still checked.
    if args.limit:
        dealers=dealers[:args.limit]
    print(f"Used inventory source discovery: {len(dealers)} dealers selected",flush=True)
    run=inventory.begin(len(dealers))
    finished=0
    listings=0
    stop=threading.Event()
    status="complete"
    try:
        with create_session() as session:
            fetcher=PoliteFetcher(session,stop,args.delay,
                    lambda t: print("  "+str(t),flush=True))
            for i,dealer in enumerate(dealers,1):
                print(f"[{i}/{len(dealers)}] {dealer.name} | {dealer.website}",flush=True)
                try:
                    pages,found=scan_one(dealer,fetcher,inventory,args.pages_per_dealer,args.quick)
                except (Exception) as exc:
                    print(f"  SKIP: {str(exc)[:170]}",flush=True)
                    inventory.record_scan(dealer,"error",0,0,str(exc))
                    pages,found=0,0
                finished+=1
                listings+=found
                inventory.update_run(run,finished,listings)
                print(f"  {pages} pages; {found} used listings saved; total records {inventory.count()['total']}",flush=True)
                if i%10==0:
                    inventory.export()
    except KeyboardInterrupt:
        status="interrupted"
        print("Interrupted, previously stored vehicles remain available",flush=True)
    except Exception as exc:
        status="error"
        print(f"Inventory crawl failed: {exc}",file=sys.stderr,flush=True)
        raise
    finally:
        inventory.update_run(run,finished,listings,status)
        inventory.export()
    print(f"Inventory {status}: {finished}/{len(dealers)} dealers, "
          f"{listings} observed listings, {inventory.count()['total']} unique saved",flush=True)
    return 0 if status=="complete" else 1


if __name__=="__main__":
    raise SystemExit(main())
