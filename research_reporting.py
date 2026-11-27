"""Local, source-labeled dealer intelligence reports. No private notes or emails."""
from __future__ import annotations
import csv
import html
import statistics
import uuid
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from database import Repository
from florida_statewide import FloridaRegistry,FLORIDA_COUNTIES
from watch_intelligence import WatchIntelligence

STYLE=("body{background:#f4f6f8;color:#243a4b;font:14px Arial;margin:0}"
       "header{background:#182e42;color:#fff;padding:35px 6%}main{max-width:1150px;"
       "margin:28px auto;padding:0 20px}section{background:#fff;border:1px solid #dce5ea;"
       "padding:23px;margin:16px 0;border-radius:7px}table{width:100%;border-collapse:collapse}"
       "th,td{padding:10px;border-bottom:1px solid #e6edf1;text-align:left}"
       "th{background:#edf2f5}h2{color:#17384e;font-size:19px}.muted{color:#667a8a}"
       "footer{padding:20px 0;color:#607788;font-size:11px}")
def esc(v):
    return html.escape("" if v is None else str(v),quote=True)
def cash(v):
    return chr(36)+format(round(v),",") if isinstance(v,(int,float)) else "—"
def grid(headers,rows):
    return ("<table><tr>"+"".join("<th>"+esc(x)+"</th>" for x in headers)+"</tr>"+
            "".join("<tr>"+"".join("<td>"+esc(x)+"</td>" for x in row)+"</tr>"
                    for row in rows)+"</table>")
def page(title,subtitle,sections):
    stamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>"+esc(title)+" | Dealer Atlas</title><style>"+STYLE+"</style></head>"
            "<body><header><small>DEALER ATLAS PROFESSIONAL / RESEARCH REPORT</small>"
            "<h1>"+esc(title)+"</h1><p>"+esc(subtitle)+" · "+stamp+"</p></header><main>"+
            "".join("<section><h2>"+esc(name)+"</h2>"+body+"</section>"
                    for name,body in sections)+
            "<footer>Locally generated. Indexed ads are not confirmed inventory, "
            "sales or revenue. Verify original sources before use.</footer></main></body></html>")

class ReportSuite:
    def __init__(self,folder):
        self.folder=Path(folder).expanduser().resolve()
        self.out=self.folder/"reports"
        self.out.mkdir(parents=True,exist_ok=True)
        self.watches=WatchIntelligence(self.folder)
    def save(self,slug,title,subtitle,sections):
        filename=(slug+"-"+datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")+
                  "-"+uuid.uuid4().hex[:6]+".html")
        path=self.out/filename
        path.write_text(page(title,subtitle,sections),encoding="utf-8")
        return path
    def inventory(self):
        return self.watches.load_inventory()
    def county_brief(self,county):
        if county not in FLORIDA_COUNTIES:
            raise ValueError("Choose one of Florida's 67 counties.")
        dealers=[x for x in Repository(self.folder).dealers()
                 if not x.exclude and x.county==county]
        ids={x.id for x in dealers}
        cars=[x for x in self.inventory() if x.get("dealer_id") in ids]
        used=[x for x in cars if x.get("condition") in ("used","certified")]
        prices=[x["price"] for x in used if isinstance(x.get("price"),int) and
                x["price"]>=1000 and x.get("status")!="price needs verification"]
        groups=Counter(x.get("make") or "Unknown" for x in cars)
        reg=next(x for x in FloridaRegistry(self.folder).county_coverage()
                 if x["county"]==county)
        stats=grid(["METRIC","OBSERVED DATA"],[
            ("Dealer discovery candidates",len(dealers)),
            ("New vehicle advertisements",sum(x.get("condition")=="new" for x in cars)),
            ("Used and CPO advertisements",len(used)),
            ("Median used/CPO asking price",
             cash(statistics.median(prices)) if prices else "Not available")])
        licensing=(
            "No complete official dealer-license snapshot established."
            if reg["total"]==0 else
            str(reg["franchise"])+" VF and "+str(reg["independent"])+
            " VI license records in imported source. May be incomplete.")
        return self.save("fl-county",county+" County Intelligence",
            "Florida publicly indexed dealership research",[
                ("Market snapshot",stats),
                ("Advertised manufacturer mix",grid(
                    ["Make","Listings"],groups.most_common(25))),
                ("Discovered businesses",grid(
                    ["Dealership","City","Brand","Source website"],
                    [(d.name,d.city,d.brand,d.website) for d in dealers[:250]])),
                ("License source coverage","<p>"+esc(licensing)+"</p>"),
                ("Limitations","<p class='muted'>Advertised listings do not prove "
                 "actual availability, completed sales, retail revenue, or market share. "
                 "Missing websites or licenses do not mean no dealership exists.</p>")
            ])
    def dealer_comparison(self,dealers):
        if len(dealers) not in (2,3) or len({x.id for x in dealers})!=len(dealers):
            raise ValueError("Choose two or three different dealerships.")
        all_cars=self.inventory()
        rows=[]
        makes={}
        for dealer in dealers:
            cars=[x for x in all_cars if x["dealer_id"]==dealer.id]
            used=[x for x in cars if x.get("condition") in ("used","certified")]
            prices=[x["price"] for x in used if isinstance(x.get("price"),int)
                    and x["price"]>=1000 and
                    x.get("status")!="price needs verification"]
            rows.append((dealer.name,dealer.city,dealer.county,
                         sum(x.get("condition")=="new" for x in cars),len(used),
                         cash(statistics.median(prices)) if prices else "—"))
            makes[dealer.id]=Counter(x.get("make") or "Unknown" for x in cars)
        top=Counter()
        for counts in makes.values():top.update(counts)
        return self.save("dealer-comparison","Dealership Comparison",
            "Public inventory advertising only",[
                ("Store overview",grid(["Dealer","City","County","New ads",
                    "Used/CPO ads","Median used asking"],rows)),
                ("Manufacturer mix",grid(["Make"]+[d.name for d in dealers],
                    [(name,)+tuple(makes[d.id][name] for d in dealers)
                     for name,_ in top.most_common(22)])),
                ("Limitations","<p class='muted'>Source coverage differs between "
                 "dealerships. Indexed ads are not confirmed stock or transactions.</p>")
            ])
    def watchlist_brief(self):
        events=self.watches.events(limit=1000)
        counts=Counter(x["event_kind"] for x in events)
        return self.save("watchlist-report","Competitor Watchlist Activity",
            "Opt-in change detection on public asking prices",[
                ("Changes",grid(["Signal","Recorded events"],[
                    ("Newly observed advertisements",counts["new_listing"]),
                    ("Observed asking-price drops",counts["asking_price_drop"]),
                    ("Observed asking-price increases",counts["asking_price_rise"])])),
                ("Activity",grid(["Watch","Change","Vehicle","Dealer",
                    "Earlier asking","Latest asking","Observed (UTC)"],[
                    (x["watch_title"],x["event_kind"].replace("_"," "),
                     x["vehicle"],x["dealership"],cash(x["old_price"]),
                     cash(x["new_price"]),x["observed_utc"]) for x in events])),
                ("Important","<p class='muted'>A missing listing is not "
                 "evidence of a sale. No inferred emails or private research notes "
                 "appear in this report.</p>")
            ])
    def export_watch_events(self):
        path=self.out/("watch-events-"+datetime.now(timezone.utc).strftime(
            "%Y%m%d-%H%M%S")+".csv")
        fields=("watch_title","event_kind","dealership","vehicle",
                "old_price","new_price","observed_utc","source_url")
        with path.open("w",newline="",encoding="utf-8-sig") as file:
            writer=csv.DictWriter(file,fieldnames=fields)
            writer.writeheader()
            for event in self.watches.events(limit=1000):
                writer.writerow({name:("'"+event[name] if
                     isinstance(event.get(name),str) and
                     event[name].startswith(("=","+","-","@"))
                     else event.get(name)) for name in fields})
        return path
