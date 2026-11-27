"""Public search-index discovery, using the documented Brave Search API (optional).

This module does not scrape Google, Bing, LinkedIn, people-search sites or social
platforms. Results are candidates until confirmed on official dealership sites.
"""
from __future__ import annotations

import re
import threading
from urllib.parse import urlparse

import requests

from core import BRAVE_URL, Dealer, brand_guess, canonical_site, clean, host

# These county anchor cities are search hints, not claims that a located dealer
# falls within a county. Any geographical result needs human verification.
COUNTY_ANCHORS = {
    'Orange': 'Orlando Winter Garden Apopka',
    'Osceola': 'Kissimmee St Cloud',
    'Seminole': 'Sanford Longwood Altamonte Springs',
    'Lake': 'Clermont Leesburg Mount Dora',
    'Brevard': 'Melbourne Cocoa Palm Bay Titusville',
    'Volusia': 'Daytona Beach DeLand New Smyrna Beach',
    'Polk': 'Lakeland Winter Haven Bartow',
    'Sumter': 'The Villages Wildwood Bushnell',
    'Marion': 'Ocala Belleview',
    'Hillsborough': 'Tampa Brandon Plant City',
    'Pinellas': 'Clearwater St Petersburg Largo',
    'Pasco': 'New Port Richey Wesley Chapel Dade City',
    'Hernando': 'Brooksville Spring Hill',
    'Citrus': 'Inverness Crystal River',
}
SEARCH_SETS = (
    'Toyota Honda Hyundai Kia Nissan Mazda Subaru',
    'Ford Lincoln Chevrolet GMC Buick Cadillac Chrysler Dodge Jeep Ram',
    'BMW Mercedes-Benz Audi Volkswagen Lexus Acura Genesis Infiniti Volvo Porsche',
    'new car franchise dealership auto sales',
)
NON_DEALER_HOSTS = {
    'google.com', 'googleusercontent.com', 'bing.com', 'yelp.com',
    'cars.com', 'cargurus.com', 'autotrader.com', 'edmunds.com', 'carfax.com',
    'truecar.com', 'facebook.com', 'linkedin.com', 'instagram.com',
    'youtube.com', 'tiktok.com', 'reddit.com', 'yellowpages.com',
    'bbb.org', 'mapquest.com', 'chamberofcommerce.com', 'dealerrater.com',
    'toyota.com', 'ford.com', 'chevrolet.com', 'honda.com', 'hyundaiusa.com',
    'kia.com', 'nissanusa.com', 'subaru.com', 'lexus.com', 'bmwusa.com',
    'mbusa.com', 'vw.com', 'audiusa.com', 'jeep.com', 'dodge.com',
    'buick.com', 'gmc.com', 'cadillac.com', 'volvocars.com',
}


def is_dealer_site_candidate(url: str) -> bool:
    domain = host(url)
    if not domain:
        return False
    return all(domain != banned and not domain.endswith('.' + banned) for banned in NON_DEALER_HOSTS)


def result_to_dealer(result: dict, county: str, search_query: str) -> Dealer | None:
    url = clean(str(result.get('url') or ''))
    website = canonical_site(url)
    if not website or not is_dealer_site_candidate(website):
        return None
    title = clean(str(result.get('title') or ''))
    detail = clean(str(result.get('description') or ''))
    sections = [clean(part) for part in re.split(r'\s+[|–—]\s+|\s+-\s+', title) if clean(part)]
    name = next((s for s in sections if brand_guess(s) and 6 <= len(s) <= 90), '')
    if not name and sections:
        name = sections[0]
    # An index result is not proof that the page is a new-car dealer.
    brand = brand_guess(' '.join((name, detail)))
    if not brand or not name or len(name) > 95:
        return None
    # Filter common search titles that are not dealership names.
    if re.match(r'(?i)^(find|best|top|list|compare|nearby|reviews|new car deals)\b', name):
        return None
    if re.search(r'(?i)\b(staff|team|meet|contact|hours|directions|inventory|vehicle)\b', name):
        # Search-index page title may say "Meet The Team - Toyota of Orlando".
        for value in sections[1:]:
            if brand_guess(value) and not re.search(r'(?i)\b(staff|team|meet|inventory)\b', value):
                name = value
                break
        else:
            return None
    return Dealer(name=name, website=website, brand=brand,
                  source=f'Brave Search index: {url}',
                  discovery_status='search-index franchise candidate: verify',
                  notes=f'Searched {county} County, FL; actual dealer location/franchise unverified. Query: {search_query}')


def discover_search(counties: list[str], api_key: str, budget: int, session: requests.Session,
                    stop: threading.Event, log) -> list[Dealer]:
    if not api_key or budget <= 0 or stop.is_set():
        return []
    discovered = []
    queried = 0
    for county in counties:
        if stop.is_set() or queried >= budget:
            break
        anchors = COUNTY_ANCHORS.get(county, county)
        for group in SEARCH_SETS:
            if stop.is_set() or queried >= budget:
                break
            query = f'new car dealership {county} County Florida {anchors} {group}'
            queried += 1
            try:
                response = session.get(
                    BRAVE_URL,
                    headers={'X-Subscription-Token': api_key.strip(), 'Accept': 'application/json'},
                    params={'q': query, 'count': 20, 'country': 'us', 'search_lang': 'en'},
                    timeout=(8, 25),
                )
                if response.status_code in (401, 402, 403):
                    log(f'Brave discovery ended: HTTP {response.status_code}. Check API key/plan.')
                    return discovered
                if response.status_code == 429:
                    log('Brave rate limit reached (HTTP 429); stopping API discovery; CSV/OSM still work.')
                    return discovered
                if response.status_code != 200:
                    log(f'Brave search: HTTP {response.status_code} for {county} County')
                    continue
                payload = response.json()
                for result in payload.get('web', {}).get('results', []):
                    if not isinstance(result, dict):
                        continue
                    candidate = result_to_dealer(result, county, query)
                    if candidate:
                        discovered.append(candidate)
            except (requests.RequestException, ValueError) as exc:
                log(f'Brave discovery problem ({county} County): {str(exc)[:150]}')
    log(f'Brave Search index: ran {queried} queries, found {len(discovered)} candidate results before deduplication.')
    return discovered
