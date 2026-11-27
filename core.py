"""Polite, public-source dealership and staff research utilities.

No authentication, paywall bypass, email guessing, or third-party people-search scraping.
"""
from __future__ import annotations

import csv
import gzip
from io import BytesIO
from defusedxml.common import DefusedXmlException
import ipaddress
import html
import json
import os
import re
import threading
import time
from defusedxml import ElementTree as ET
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urljoin, urlparse, urldefrag
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from florida_statewide import FLORIDA_COUNTIES

APP_AGENT = "CentralFLDealerResearchBot/1.0 (+public-business-research; respects robots.txt)"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
COUNTY_GROUPS = {
    "Metro Orlando (4 counties)": ["Orange", "Osceola", "Seminole", "Lake"],
    "Extended Central Florida (9 counties)": [
        "Orange", "Osceola", "Seminole", "Lake", "Brevard", "Volusia",
        "Polk", "Sumter", "Marion",
    ],
    "Wide Central Florida (14 counties)": [
        "Orange", "Osceola", "Seminole", "Lake", "Brevard", "Volusia",
        "Polk", "Sumter", "Marion", "Hillsborough", "Pinellas", "Pasco",
        "Hernando", "Citrus",
    ],
    "Florida statewide (67 counties)": list(FLORIDA_COUNTIES),
    "CSV seeds only": [],
}
BRANDS = {
    "acura", "alfa romeo", "aston martin", "audi", "bentley", "bmw", "buick",
    "cadillac", "chevrolet", "chrysler", "dodge", "fiat", "ford", "genesis",
    "gmc", "honda", "hyundai", "infiniti", "jaguar", "jeep", "kia",
    "lamborghini", "land rover", "lexus", "lincoln", "maserati", "mazda",
    "mercedes", "mini", "mitsubishi", "nissan", "polestar", "porsche",
    "ram", "rivian", "rolls royce", "subaru", "tesla", "toyota", "volkswagen",
    "volvo", "mclaren",
}
STAFF_TERMS = (
    "staff", "our-team", "meet-the-team", "meet-our-team", "team-members",
    "management", "leadership", "our-people", "employees", "meet-our-staff",
    "team", "sales-team", "service-team", "our-staff", "staff-directory", "personnel",
    "meet-our-people", "people-at", "about-us/team", "meet-our-managers",
    "meet-the-staff", "dealership/team", "about-us/our-team",
)
OTHER_TERMS = ("about-us", "about", "contact-us")
BAD_PATH_TERMS = ("/inventory/", "/used-", "/new-", "/vehicles/", "/finance/",
                  "/service/schedule", "/privacy", "/terms", "/legal", "/login")
EMAIL_RE = re.compile(r"(?<![\w.+-])([A-Z0-9][A-Z0-9._%+\-]{0,63}@[A-Z0-9.-]+\.[A-Z]{2,24})(?![\w.-])", re.I)
PERSON_NAME = re.compile(r"^[A-ZÀ-ÖØ-Þ][\wÀ-ÿ'’.-]+(?:\s+[A-ZÀ-ÖØ-Þ][\wÀ-ÿ'’.-]+){1,3}$", re.U)
GENERIC_LOCAL = {"sales", "service", "support", "info", "contact", "hello", "office", "parts",
                 "internet", "marketing", "careers", "jobs", "hr", "admin", "billing", "reception",
                 "customerservice", "customer.service", "webmaster", "appointments", "general",
                 "fleet", "collision", "bodyshop", "no-reply", "noreply", "privacy"}
EXCLUDE_NAMES = {"meet our team", "our sales team", "meet the team", "our management team",
                 "our service team", "contact our team", "our leadership team", "meet our staff",
                 "contact us today", "schedule a service", "learn more about", "the management team",
                 "new car inventory", "used car inventory", "our dealership team", "meet our people"}


@dataclass
class Dealer:
    name: str
    city: str = ""
    website: str = ""
    brand: str = ""
    source: str = ""
    address: str = ""
    discovery_status: str = "review new-car status"
    scan_status: str = "not scanned"
    pages_scanned: int = 0
    employees_found: int = 0
    direct_emails_found: int = 0
    notes: str = ""
    id: str = ""
    review_status: str = "unreviewed"
    exclude: bool = False
    staff_url: str = ""
    last_scanned: str = ""
    county: str = ""


@dataclass
class Employee:
    dealership: str
    city: str
    website: str
    name: str
    title: str
    email: str
    email_status: str
    source_urls: str
    collected_utc: str
    other_emails: str = ""
    id: str = ""
    dealer_id: str = ""
    review_status: str = "unreviewed"
    email_provenance: str = ""


@dataclass
class GeneralContact:
    dealership: str
    city: str
    email: str
    source_url: str
    collected_utc: str
    id: str = ""
    dealer_id: str = ""


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def public_hostname(value: str) -> bool:
    """Reject direct URLs to private, loopback and link-local network hosts."""
    name = (value or '').strip().lower().strip('.')
    if not name or name in ('localhost',) or name.endswith(('.local', '.internal')):
        return False
    try:
        ip = ipaddress.ip_address(name)
        return ip.is_global
    except ValueError:
        pass
    return '.' in name and all(p for p in name.split('.'))


def canonical_site(url: str) -> str:
    url = clean(url)
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    p = urlparse(url)
    if p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password:
        return ""
    if not public_hostname(p.hostname):
        return ''
    try:
        if p.port not in (None, 80, 443):
            return ''
    except ValueError:
        return ''
    return f"{p.scheme}://{p.netloc}/"


def host(url: str) -> str:
    name = (urlparse(url).hostname or "").lower()
    return name[4:] if name.startswith("www.") else name


def same_site(url: str, root: str) -> bool:
    # Deliberately strict: related domains and staff directory vendors need a CSV seed.
    return bool(host(url) and host(url) == host(root))


def safe_url(url: str, root: str) -> str:
    url, _ = urldefrag(urljoin(root, url))
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not same_site(url, root):
        return ""
    try:
        if p.username or p.password or p.port not in (None, 80, 443) or not public_hostname(p.hostname or ''):
            return ''
    except ValueError:
        return ''
    # Remove query strings (often tracking and potentially infinite combinations).
    return p._replace(query="", fragment="").geturl()


def build_overpass_query(counties: list[str]) -> str:
    # Administrative county boundary areas, rather than a broad rectangle that may
    # quietly include dealerships in another county.
    if not counties:
        raise ValueError("At least one Florida county is required")
    pattern = "^(" + "|".join(re.escape(x) for x in counties) + ") County$"
    return f'''[out:json][timeout:120];
area["ISO3166-2"="US-FL"]["admin_level"="4"]->.fl;
relation(area.fl)["boundary"="administrative"]["admin_level"="6"]["name"~"{pattern}"];
map_to_area->.county_areas;
(
  nwr["shop"="car"](area.county_areas);
);
out center tags;'''


def brand_guess(text: str) -> str:
    text = (text or "").lower()
    for brand in sorted(BRANDS, key=len, reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(brand) + r"(?![a-z])", text):
            return brand.title() if brand not in {"bmw", "gmc", "mini", "ram"} else brand.upper()
    return ""


def plausible_new_car(name: str, brand: str, tags: dict | None = None) -> str:
    tags = tags or {}
    lower = (name + " " + str(tags.get("description", ""))).lower()
    if tags.get("second_hand") in ("yes", "only") or any(x in lower for x in ("used car only", "pre-owned only", "buy here pay here", "auto parts", "parts store", "tire shop", "body shop", "collision center", "auto repair")):
        return "probably used-only: review"
    if brand or brand_guess(name):
        return "franchised-brand candidate: verify"
    return "unverified: may be used-only"


def discover_osm(counties: list[str], session: requests.Session, stop: threading.Event,
                 log: Callable[[str], None]) -> list[Dealer]:
    if not counties or stop.is_set():
        return []
    log(f"Querying OpenStreetMap for car dealers in {', '.join(counties)} counties…")
    try:
        response = session.post(OVERPASS_URL, data={"data": build_overpass_query(counties)}, timeout=(15, 145))
        if response.status_code in (429, 502, 503, 504):
            log(f"OpenStreetMap busy (HTTP {response.status_code}). Try again later or import seed CSV.")
            return []
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        log(f"OpenStreetMap discovery failed: {exc}")
        return []
    dealers: list[Dealer] = []
    for item in payload.get("elements", []):
        tags = item.get("tags", {})
        name = clean(tags.get("name", ""))
        if not name:
            continue
        website = canonical_site(tags.get("website") or tags.get("contact:website") or tags.get("url") or "")
        address = clean(" ".join(str(tags.get(x, "")) for x in
                                 ("addr:housenumber", "addr:street", "addr:city", "addr:postcode") if tags.get(x)))
        brand = brand_guess(clean(tags.get("brand", ""))) or brand_guess(name)
        dealers.append(Dealer(name=name, city=clean(tags.get("addr:city", "")), website=website,
                              brand=brand, source=f"https://www.openstreetmap.org/{item.get('type', '')}/{item.get('id', '')}",
                              address=address, discovery_status=plausible_new_car(name, brand, tags),
                              notes="Website missing from OSM" if not website else "",
                              county=counties[0] if len(counties)==1 else ""))
    log(f"Found {len(dealers)} OSM car-dealer candidates. OSM is incomplete; verify franchise/new-car status.")
    return dealers


def load_seeds(path: str) -> list[Dealer]:
    if not path:
        return []
    with open(path, newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    result = []
    for row in rows:
        name = clean(row.get("name", ""))
        if not name:
            continue
        brand = clean(row.get("brand", "")) or brand_guess(name)
        status = "confirmed by supplied seed" if clean(row.get("new_car_confirmed", "")).lower() in ("yes", "true", "1") else plausible_new_car(name, brand)
        result.append(Dealer(name=name, city=clean(row.get("city", "")), brand=brand,
                             website=canonical_site(row.get("website", "")),
                             address=clean(row.get("address", "")),
                             source=clean(row.get("source", "")) or "Manual seed CSV",
                             discovery_status=status, staff_url=clean(row.get("staff_url", "")),
                             notes=clean(row.get("notes", ""))))
    return result


def merge_dealers(dealers: Iterable[Dealer]) -> list[Dealer]:
    result: dict[str, Dealer] = {}
    for d in dealers:
        # One dealer group can host multiple franchises on the same website.
        # Name is part of the key, so sibling franchises do not overwrite each other.
        key = re.sub(r'\W+', '', d.name.casefold()) + '|' + (host(d.website) or d.city.casefold())
        if not key:
            continue
        if key not in result:
            result[key] = d
        else:
            old = result[key]
            old.source = " | ".join(dict.fromkeys((old.source + " | " + d.source).split(" | ")))
            old.website = old.website or d.website
            old.city = old.city or d.city
            old.address = old.address or d.address
            old.brand = old.brand or d.brand
            old.staff_url = old.staff_url or d.staff_url
            old.notes = old.notes or d.notes
            if d.discovery_status == "confirmed by supplied seed":
                old.discovery_status = d.discovery_status
    return sorted(result.values(), key=lambda d: (d.city.lower(), d.name.lower()))


def normalize_email(raw: str) -> list[str]:
    # De-obfuscate only emails actually printed in public page text.
    from urllib.parse import unquote
    raw = unquote(html.unescape(raw or ""))
    raw = re.sub(r"(?i)\s*(?:\[at\]|\(at\))\s*", "@", raw)
    raw = re.sub(r"(?i)\s*(?:\[dot\]|\(dot\))\s*", ".", raw)
    found = []
    for email in EMAIL_RE.findall(raw):
        email = email.lower().strip(".,;:()[]<>")
        local, _, domain = email.partition("@")
        if (len(email) <= 254 and not email.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg"))
                and ".." not in email and not domain.endswith(("example.com", "example.org", "example.net", "test.com", ".invalid", ".example", "localhost"))):
            found.append(email)
    return list(dict.fromkeys(found))


def find_emails(node) -> list[str]:
    chunks = []
    for a in node.select('a[href^="mailto:"]'):
        chunks.append(a.get("href", "")[7:].split("?", 1)[0])
    chunks.append(node.get_text(" ", strip=True))
    # Some public staff pages include addresses in structured attributes.
    for a in node.select('[data-email], [data-mail]'):
        chunks.append(a.get('data-email', '') or a.get('data-mail', ''))
    emails = []
    for part in chunks:
        emails.extend(normalize_email(part))
    return list(dict.fromkeys(emails))


def is_generic_email(email: str) -> bool:
    local = email.split("@", 1)[0].lower()
    return local in GENERIC_LOCAL or local.startswith(("noreply", "no-reply", "donotreply"))


def is_person_name(value: str) -> bool:
    value = clean(value)
    if not PERSON_NAME.fullmatch(value) or value.lower() in EXCLUDE_NAMES or any(x.isdigit() for x in value):
        return False
    bits = value.lower().split()
    prohibited = {"team", "staff", "inventory", "specials", "dealership", "department",
                  "service", "sales", "parts", "finance", "management", "privacy", "today",
                  "vehicle", "customer", "director", "manager", "advisor", "president",
                  "general", "our", "contact", "new", "used"}
    return not any(w in prohibited for w in bits)


def node_text(n) -> str:
    return clean(n.get_text(" ", strip=True)) if n else ""


def person_card_data(card) -> tuple[str, str]:
    name = ""
    title = ""
    for selector in ('[itemprop="name"]', '.staff-name', '.employee-name', '.team-member-name',
                     '.person-name', '.name', 'h2', 'h3', 'h4', 'strong'):
        for n in card.select(selector):
            proposed = node_text(n)
            if is_person_name(proposed):
                name = proposed
                break
        if name:
            break
    if not name:
        return "", ""
    for selector in ('[itemprop="jobTitle"]', '.staff-title', '.employee-title',
                     '.job-title', '.position', '.role', '.department', '.title', 'p'):
        for n in card.select(selector):
            proposed = node_text(n)
            if (2 <= len(proposed) <= 85 and proposed != name and "@" not in proposed
                    and "http" not in proposed.lower() and not is_person_name(proposed)):
                title = proposed
                break
        if title:
            break
    return name, title


def jsonld_people(soup: BeautifulSoup) -> list[tuple[str, str, str]]:
    found = []
    def walk(node):
        if isinstance(node, list):
            for child in node:
                walk(child)
        elif isinstance(node, dict):
            type_ = node.get("@type", "")
            type_names = [str(t).lower().split("/")[-1] for t in (type_ if isinstance(type_, list) else [type_])]
            if "person" in type_names:
                name = clean(str(node.get("name", "")))
                if is_person_name(name):
                    email = normalize_email(str(node.get("email", "")))
                    found.append((name, clean(str(node.get("jobTitle", ""))), email[0] if email else ""))
            for child in node.values():
                if isinstance(child, (dict, list)):
                    walk(child)
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            walk(json.loads(script.string or script.get_text()))
        except (ValueError, TypeError):
            continue
    return found




def embedded_staff_json(soup: BeautifulSoup, url: str) -> list[tuple[str, str, str]]:
    """Read clearly labeled *public* staff objects embedded in initial HTML.

    Avoid blindly treating customer reviews/testimonials as employee records.
    """
    if not any(term in urlparse(url).path.lower().replace('_', '-') for term in STAFF_TERMS):
        return []
    results = []
    def walk(node, context=''):
        if isinstance(node, list):
            for entry in node[:1500]:
                walk(entry, context)
        elif isinstance(node, dict):
            if context in ('staff', 'employees', 'team', 'teamMembers', 'personnel', 'staffMembers'):
                name = clean(str(node.get('name', '')))
                title = clean(str(node.get('jobTitle') or node.get('position') or node.get('title') or ''))
                email = normalize_email(str(node.get('email') or ''))
                if is_person_name(name) and (title or email):
                    results.append((name, title[:100], email[0] if email else ''))
            for key, value in node.items():
                if isinstance(value, (list, dict)):
                    walk(value, str(key) if str(key) in ('staff', 'employees', 'team', 'teamMembers', 'personnel', 'staffMembers') else context)
    for script in soup.select('script[type="application/json"], script#__NEXT_DATA__, script[type="application/ld+json"]'):
        raw = script.string or script.get_text()
        if not raw or len(raw) > 600_000:
            continue
        try:
            walk(json.loads(raw))
        except (ValueError, TypeError, RecursionError):
            continue
    return results


def extract_staff(html_text: str, url: str, dealer: Dealer) -> tuple[list[Employee], list[GeneralContact]]:
    soup = BeautifulSoup(html_text, "html.parser")
    collected = timestamp()
    people: list[Employee] = []
    associated_emails: set[str] = set()
    selectors = [
        '[itemtype*="schema.org/Person"]', '[itemtype*="/Person"]',
        '.vcard', '.h-card', '[class*="staff-card"]', '[class*="staff-member"]',
        '[class*="employee-card"]', '[class*="employee-item"]',
        '[class*="team-member"]', '[class*="person-card"]',
        '[class*="staff-profile"]', '[class*="team-card"]',
        '[class*="staff_item"]', '[class*="team_item"]',
        '[class*="teamMember"]', '[class*="employee-profile"]',
        'article[class*="staff"]', 'article[class*="employee"]',
        'div[class*="staff-bio"]', 'div[class*="employee-bio"]',
    ]
    for card in soup.select(", ".join(selectors)):
        # Require a compact, individual block; skip wrappers containing multiple staff cards.
        if len(node_text(card)) > 1300:
            continue
        nested = card.select(", ".join(selectors))
        if nested:
            continue
        name, role = person_card_data(card)
        if not name:
            continue
        emails = [e for e in find_emails(card) if not is_generic_email(e)]
        for email in emails:
            associated_emails.add(email)
        people.append(Employee(dealer.name, dealer.city, dealer.website, name, role,
                               emails[0] if emails else "", "public direct email" if emails else "not published",
                               url, collected, " | ".join(emails[1:]),
                               email_provenance='staff profile HTML' if emails else ''))
    for name, role, email in jsonld_people(soup) + embedded_staff_json(soup, url):
        if email and not is_generic_email(email):
            associated_emails.add(email)
        else:
            email = ""
        people.append(Employee(dealer.name, dealer.city, dealer.website, name, role, email,
                               "public direct email" if email else "not published", url, collected,
                               email_provenance='embedded structured data' if email else ''))
    # Fallback for simple /staff pages without common CSS card classes.
    # A heading must be in a short, single-person parent block to avoid page-wide
    # footer addresses being incorrectly attributed to one employee.
    if any(term in urlparse(url).path.lower().replace("_", "-") for term in STAFF_TERMS):
        already = {p.name.casefold() for p in people}
        for heading in soup.select("h2, h3, h4"):
            name = node_text(heading)
            if not is_person_name(name) or name.casefold() in already:
                continue
            card = heading.parent
            if card is None or len(node_text(card)) > 420:
                continue
            if sum(is_person_name(node_text(h)) for h in card.select("h2, h3, h4")) != 1:
                continue
            role = ""
            for node in card.select("[class*=role], [class*=position], [class*=title], p"):
                possible = node_text(node)
                if possible != name and 2 <= len(possible) <= 80 and "@" not in possible:
                    role = possible
                    break
            # Avoid generating names that could be marketing blurbs, require
            # an employee role or direct published address in this block.
            emails = [e for e in find_emails(card) if not is_generic_email(e)]
            if not role and not emails:
                continue
            for email in emails:
                associated_emails.add(email)
            people.append(Employee(dealer.name, dealer.city, dealer.website, name, role,
                                   emails[0] if emails else "", "public direct email" if emails else "not published",
                                   url, collected, " | ".join(emails[1:]),
                               email_provenance='staff profile HTML' if emails else ''))
            already.add(name.casefold())
    # Never assign an email from a page footer / dealership general contact to a person.
    general = [GeneralContact(dealer.name, dealer.city, email, url, collected)
               for email in find_emails(soup) if email not in associated_emails and is_generic_email(email)]
    return merge_people(people), general


def merge_people(rows: Iterable[Employee]) -> list[Employee]:
    combined: dict[tuple[str, str], Employee] = {}
    for r in rows:
        key = (host(r.website) or r.dealership.lower(), re.sub(r"\s+", " ", r.name.lower()))
        if key not in combined:
            combined[key] = r
        else:
            current = combined[key]
            all_emails = list(dict.fromkeys(
                ([current.email] if current.email else [])
                + [e for e in current.other_emails.split(" | ") if e]
                + ([r.email] if r.email else [])
                + [e for e in r.other_emails.split(" | ") if e]
            ))
            current.email = all_emails[0] if all_emails else ""
            current.other_emails = " | ".join(all_emails[1:])
            current.email_status = "public direct email" if all_emails else "not published"
            if not current.title and r.title:
                current.title = r.title
            if not current.email_provenance and r.email_provenance:
                current.email_provenance = r.email_provenance
            if current.review_status == 'unreviewed' and r.review_status != 'unreviewed':
                current.review_status = r.review_status
            sources = list(dict.fromkeys((current.source_urls + " | " + r.source_urls).split(" | ")))
            current.source_urls = " | ".join(sources)
    return sorted(combined.values(), key=lambda p: (p.dealership.lower(), p.name.lower()))


def merge_general(rows: Iterable[GeneralContact]) -> list[GeneralContact]:
    combined: dict[tuple[str, str], GeneralContact] = {}
    for r in rows:
        key = (r.dealership.lower(), r.email.lower())
        if key not in combined:
            combined[key] = r
    return sorted(combined.values(), key=lambda x: (x.dealership.lower(), x.email))


class PoliteFetcher:
    """Serial same-host HTTP requests, robots checks, and per-host pacing."""
    def __init__(self, session: requests.Session, stop: threading.Event, min_delay: float,
                 log: Callable[[str], None]):
        self.session, self.stop, self.min_delay, self.log = session, stop, max(2.0, min_delay), log
        self.robots: dict[str, RobotFileParser | None] = {}
        self.robots_delay: dict[str, float] = {}
        self.last_request: dict[str, float] = {}
        self.blocked: set[str] = set()

    def _wait(self, hostname: str):
        delay = max(self.min_delay, self.robots_delay.get(hostname, 0))
        until = self.last_request.get(hostname, 0) + delay
        while not self.stop.is_set() and time.monotonic() < until:
            self.stop.wait(min(.2, max(0, until - time.monotonic())))
        if self.stop.is_set():
            raise InterruptedError("Stopped")
        self.last_request[hostname] = time.monotonic()

    def _robots(self, url: str) -> bool:
        p = urlparse(url)
        key = p.netloc.lower()
        if key in self.blocked:
            return False
        if key not in self.robots:
            robots_url = f"{p.scheme}://{p.netloc}/robots.txt"
            try:
                self._wait(key)
                r = self.session.get(robots_url, timeout=(8, 15), allow_redirects=False)
                # Some official dealerships redirect /robots.txt from www to apex.
                # Only follow it when it stays on the same authorized site.
                for _ in range(2):
                    if r.status_code not in (301, 302, 303, 307, 308):
                        break
                    target = safe_url(r.headers.get('Location', ''), f'{p.scheme}://{p.netloc}/')
                    if not target or not urlparse(target).path.endswith('/robots.txt'):
                        break
                    self._wait(key)
                    r = self.session.get(target, timeout=(8, 15), allow_redirects=False)
                if r.status_code == 404 or r.status_code == 410:
                    self.robots[key] = None  # No rules published.
                elif r.status_code == 200:
                    rp = RobotFileParser()
                    rp.parse(r.text.splitlines())
                    self.robots[key] = rp
                    rate = rp.request_rate("CentralFLDealerResearchBot")
                    rule_delay = rp.crawl_delay("CentralFLDealerResearchBot") or 0
                    if rate and rate.requests > 0:
                        rule_delay = max(rule_delay, rate.seconds / rate.requests)
                    self.robots_delay[key] = max(0, rule_delay)
                else:
                    self.log(f"Skip {key}: robots.txt HTTP {r.status_code}; failing closed")
                    self.blocked.add(key)
                    return False
            except requests.RequestException as exc:
                self.log(f"Skip {key}: could not check robots.txt ({exc})")
                self.blocked.add(key)
                return False
        rp = self.robots[key]
        return rp is None or rp.can_fetch("CentralFLDealerResearchBot", url)

    def sitemaps(self, root: str) -> list[str]:
        if not self._robots(root):
            return []
        key = urlparse(root).netloc.lower()
        parser = self.robots.get(key)
        return [u for u in (parser.site_maps() if parser else []) or [] if safe_url(u, root)]

    def get(self, url: str, root: str, *, max_bytes: int = 2_000_000,
            allow_pdf: bool = False) -> tuple[str, bytes] | None:
        url = safe_url(url, root)
        if not url:
            return None
        for _ in range(4):
            if self.stop.is_set() or not self._robots(url):
                return None
            hostname = urlparse(url).netloc.lower()
            self._wait(hostname)
            try:
                with self.session.get(url, timeout=(8, 25), allow_redirects=False, stream=True) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        new = safe_url(response.headers.get("Location", ""), root)
                        if not new or new == url:
                            return None
                        url = new
                        continue
                    if response.status_code in (403, 429):
                        self.log(f"Skipping {host(root)}: HTTP {response.status_code} (access denied or rate limited)")
                        self.blocked.add(hostname)
                        return None
                    if response.status_code != 200:
                        return None
                    content_type = response.headers.get("Content-Type", "").lower()
                    if not ("html" in content_type or "xml" in content_type or "text/plain" in content_type
                            or (allow_pdf and "application/pdf" in content_type)):
                        return None
                    total = bytearray()
                    for chunk in response.iter_content(chunk_size=32768):
                        if self.stop.is_set():
                            return None
                        total.extend(chunk)
                        if len(total) > max_bytes:
                            return None
                    return url, bytes(total)
            except InterruptedError:
                return None
            except requests.RequestException as exc:
                self.log(f"Request failure {url}: {str(exc)[:120]}")
                return None
        return None


def extract_links(page_html: str, current_url: str, site: str) -> list[str]:
    soup = BeautifulSoup(page_html, "html.parser")
    scored: dict[str, int] = {}
    for a in soup.select("a[href]"):
        value = safe_url(a.get("href", ""), site)
        if not value or any(x in urlparse(value).path.lower() for x in BAD_PATH_TERMS):
            continue
        label = clean(a.get_text(" ", strip=True)).lower()
        path = urlparse(value).path.lower().replace("_", "-")
        score = (10 if any(x in path for x in STAFF_TERMS) else 0)
        score += 5 if any(x in label for x in ("our team", "meet the staff", "staff directory", "leadership", "meet our team")) else 0
        score += 1 if any(x in path for x in OTHER_TERMS) else 0
        if score:
            scored[value] = max(score, scored.get(value, 0))
    return sorted(scored, key=lambda u: (-scored[u], u))


def sitemap_staff_urls(xml_bytes: bytes, root: str) -> tuple[list[str], list[str]]:
    try:
        if xml_bytes[:2] == b'\x1f\x8b':
            with gzip.GzipFile(fileobj=BytesIO(xml_bytes)) as source:
                xml_bytes = source.read(4_000_001)
            if len(xml_bytes) > 4_000_000:
                return [], []
        root_xml = ET.fromstring(xml_bytes)
    except (ET.ParseError, OSError, DefusedXmlException):
        return [], []
    pages, submaps = [], []
    for element in root_xml.iter():
        if element.tag.rsplit("}", 1)[-1] != "loc" or not element.text:
            continue
        url = safe_url(clean(element.text), root)
        if not url:
            continue
        if urlparse(url).path.lower().endswith((".xml", ".xml.gz")):
            submaps.append(url)
        elif any(term in urlparse(url).path.lower().replace("_", "-") for term in (*STAFF_TERMS, *OTHER_TERMS)):
            pages.append(url)
    return list(dict.fromkeys(pages)), list(dict.fromkeys(submaps))


def brave_staff_urls(api_key: str, site: str, session: requests.Session,
                    log: Callable[[str], None]) -> list[str]:
    if not api_key:
        return []
    q = f'site:{host(site)} ("staff" OR "meet our team" OR "employees")'
    try:
        r = session.get(BRAVE_URL, headers={"X-Subscription-Token": api_key.strip(), "Accept": "application/json"},
                        params={"q": q, "count": 10, "country": "us"}, timeout=(8, 20))
        if r.status_code != 200:
            log(f"Brave Search API returned HTTP {r.status_code}; staff index search skipped")
            return []
        values = [safe_url(x.get("url", ""), site) for x in r.json().get("web", {}).get("results", [])]
        return [u for u in dict.fromkeys(values) if u]
    except (requests.RequestException, ValueError) as exc:
        log(f"Brave Search API unavailable: {exc}")
        return []


def scan_dealer(dealer: Dealer, fetcher: PoliteFetcher, session: requests.Session,
                max_pages: int, brave_api_key: str, log: Callable[[str], None],
                *, page_event: Callable[[str, str, int], None] | None = None,
                renderer=None) -> tuple[list[Employee], list[GeneralContact]]:
    if not dealer.website:
        dealer.scan_status = "missing website"
        return [], []
    site = canonical_site(dealer.website)
    if not site:
        dealer.scan_status = "invalid website"
        return [], []
    queue = [site]
    if dealer.staff_url:
        staff_page = safe_url(dealer.staff_url, site)
        if staff_page:
            queue.append(staff_page)
        else:
            log(f'Ignoring staff_url outside official dealership website: {dealer.staff_url}')
    searched: set[str] = set()
    employees: list[Employee] = []
    general: list[GeneralContact] = []
    # Sitemaps: at most three sitemap files + capped listing to avoid huge crawls.
    maps = [urljoin(site, '/sitemap.xml')]
    if hasattr(fetcher, 'sitemaps'):
        maps = list(dict.fromkeys(fetcher.sitemaps(site) + maps))
    seen_maps = set()
    while maps and len(seen_maps) < 12 and not fetcher.stop.is_set():
        map_url = maps.pop(0)
        if map_url in seen_maps:
            continue
        seen_maps.add(map_url)
        response = fetcher.get(map_url, site)
        if response:
            pages, next_maps = sitemap_staff_urls(response[1], site)
            queue.extend(pages[:120])
            maps.extend(next_maps[:12])
    if brave_api_key and not fetcher.stop.is_set():
        queue.extend(brave_staff_urls(brave_api_key, site, session, log))
    # Many live dealer CMSs (Dealer.com, DealerOn, Dealer Inspire) publish
    # staff.aspx or /dealership/staff.htm even when sitemaps contain only
    # generic /about pages. Try known patterns regardless of sitemap results,
    # after higher-confidence published links have been examined.
    fallback = [urljoin(site, path.lstrip('/')) for path in (
        '/staff.aspx', '/staff', '/staff/', '/about-us/staff/',
        '/about-us/staff', '/our-team', '/meet-the-team',
        '/meet-our-team', '/dealership-staff',
        '/dealership/staff.htm', '/dealership/staff/',
        '/dealership/sales-staff.htm', '/dealership/service-staff.htm',
        '/team', '/team/', '/meet-the-team/', '/leadership/',
        '/management/', '/about-us/our-team', '/our-staff',
    )]
    queue = list(dict.fromkeys(queue))
    # Always leave budget for known staff paths; do not let /about and
    # /contact sitemap entries consume the full crawl allocation.
    guaranteed = [url for url in fallback[:6] if url not in queue]
    queue = list(dict.fromkeys([site] + guaranteed + queue))
    while (queue or fallback) and len(searched) < max_pages and not fetcher.stop.is_set():
        if not queue:
            queue, fallback = fallback, []
        link = queue.pop(0)
        link = safe_url(link, site)
        if not link or link in searched:
            continue
        searched.add(link)
        response = fetcher.get(link, site)
        if response is None:
            if page_event:
                page_event(link, 'unavailable or disallowed', 0)
            continue
        final_url, content = response
        if final_url.endswith(".xml"):
            continue
        try:
            text = content.decode("utf-8", errors="replace")
            found, contact = extract_staff(text, final_url, dealer)
            if (renderer is not None and not found and any(t in final_url.lower() for t in STAFF_TERMS)):
                try:
                    rendered = renderer.render(final_url, site, fetcher)
                    if rendered:
                        found, contact = extract_staff(rendered, final_url, dealer)
                except Exception as exc:
                    log(f'Optional browser render skipped at {final_url}: {str(exc)[:130]}')
            employees.extend(found)
            general.extend(contact)
            candidates = extract_links(text, final_url, site)
            if urlparse(final_url).path in ("", "/") and dealer.discovery_status != "confirmed by supplied seed":
                soup = BeautifulSoup(text, "html.parser")
                for a in soup.select("a[href]"):
                    label = node_text(a).lower()
                    path = urlparse(a.get("href", "")).path.lower()
                    if ("new inventory" in label or "new vehicles" in label or
                            re.search(r"/(new-inventory|new-vehicles|new-cars)(/|$)", path)):
                        dealer.discovery_status = "new inventory linked on website: verify"
                        break
            for candidate in candidates:
                if candidate not in searched and candidate not in queue:
                    queue.append(candidate)
            dealer.pages_scanned += 1
            if page_event:
                page_event(final_url, 'scanned', len(found))
        except Exception as exc:
            log(f"Could not parse {final_url}: {exc}")
            if page_event:
                page_event(final_url, 'parse error', 0)
    employees = merge_people(employees)
    dealer.employees_found = len(employees)
    dealer.direct_emails_found = sum((1 if x.email else 0) +
                                     len([e for e in x.other_emails.split(" | ") if e]) for x in employees)
    dealer.scan_status = "stopped" if fetcher.stop.is_set() else ("scanned" if dealer.pages_scanned else "no accessible pages")
    return employees, merge_general(general)


def write_csv(path: Path, rows: Iterable[object], record_type: type) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(record_type.__dataclass_fields__))
        writer.writeheader()
        for item in rows:
            # Protect spreadsheet viewers from CSV formula injection.
            data = asdict(item)
            for key, value in data.items():
                if isinstance(value, str) and value.startswith(('=', '+', '-', '@', '\t', '\r')):
                    data[key] = "'" + value
            writer.writerow(data)
    os.replace(temp, path)


def load_dealers(path: Path) -> list[Dealer]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        allowed = set(Dealer.__dataclass_fields__)
        result = []
        for r in rows:
            record = {k: v for k, v in r.items() if k in allowed}
            for number in ('pages_scanned', 'employees_found', 'direct_emails_found'):
                record[number] = int(record.get(number) or 0)
            if 'exclude' in record:
                record['exclude'] = str(record['exclude']).casefold() in ('yes', 'true', '1')
            result.append(Dealer(**record))
        return result


def create_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": APP_AGENT, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5"})
    return s


def save_report(folder: Path, dealers: list[Dealer], staff: list[Employee],
                general: list[GeneralContact], history: list[str]) -> None:
    write_csv(folder / "dealerships.csv", dealers, Dealer)
    write_csv(folder / "employees.csv", merge_people(staff), Employee)
    write_csv(folder / "general_contacts.csv", merge_general(general), GeneralContact)
    (folder / "run_log.txt").write_text("\n".join(history) + "\n", encoding="utf-8")
