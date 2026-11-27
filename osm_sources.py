"""Fault-tolerant public OSM county discovery, with explicit source outcomes.

Never interpret an HTTP failure as a successful empty county. Respect 429 and
Retry-After. Only approved, documented public Overpass endpoints are queried.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from urllib.parse import urlparse
import threading
import time

import requests

from core import (
    Dealer, brand_guess, build_overpass_query, canonical_site, clean,
    plausible_new_car
)

ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
RETRYABLE = {500, 502, 503, 504}
OSM_ENTITY_TYPES = {"node", "way", "relation"}


@dataclass
class CountyDiscoveryResult:
    outcome: str
    dealers: list[Dealer] = field(default_factory=list)
    endpoint: str = ""
    http_status: int | None = None
    message: str = ""
    attempts: int = 0
    retry_after_seconds: int = 0


def parse_county_response(payload, county: str):
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise ValueError("Overpass response is missing a valid elements array.")
    dealers = []
    seen = set()
    for item in payload["elements"]:
        if not isinstance(item, dict) or item.get("type") not in OSM_ENTITY_TYPES:
            continue
        identifier = item.get("id")
        if not isinstance(identifier, int) or identifier <= 0:
            continue
        key = (item["type"], identifier)
        if key in seen:
            continue
        tags = item.get("tags") or {}
        if not isinstance(tags, dict) or tags.get("shop") != "car":
            continue
        name = clean(tags.get("name") or "")
        if not name:
            continue
        seen.add(key)
        website = canonical_site(
            tags.get("website") or tags.get("contact:website") or tags.get("url") or ""
        )
        city = clean(tags.get("addr:city") or "")
        address = clean(" ".join(str(tags.get(k, "")) for k in (
            "addr:housenumber", "addr:street", "addr:city", "addr:postcode"
        ) if tags.get(k)))
        brand = brand_guess(clean(tags.get("brand") or "")) or brand_guess(name)
        source = "https://www.openstreetmap.org/{}/{}".format(item["type"], identifier)
        dealers.append(Dealer(
            name=name, city=city, county=county, website=website,
            brand=brand, address=address, source=source,
            discovery_status=plausible_new_car(name, brand, tags),
            notes="OpenStreetMap county boundary candidate; license not verified."
        ))
    return dealers


def _retry_after(response):
    try:
        return max(0, min(86400, int(response.headers.get("Retry-After", "0"))))
    except (ValueError, TypeError, AttributeError):
        return 0


def fetch_county(county, session, stop, log, endpoints=ENDPOINTS,
                 sleep=time.sleep, health=None):
    """Get a source-disposition result, even for a legitimate zero-dealer county.

    Never throw away a successfully parsed empty Overpass response. Never
    fetch an alternative Overpass endpoint following a 429 rate-limit reply.
    """
    query = build_overpass_query([county])
    messages = []
    attempts = 0
    for endpoint_index,endpoint in enumerate(endpoints):
        if stop.is_set():
            return CountyDiscoveryResult("stopped", message="Discovery cancelled.",
                                         attempts=attempts)
        if urlparse(endpoint).scheme != "https":
            raise ValueError("Overpass endpoint must use HTTPS.")
        if health is not None and health.get(endpoint,0)>time.monotonic():
            messages.append(urlparse(endpoint).hostname+" in source cooldown")
            log("  Skipping temporarily unhealthy Overpass provider.")
            continue
        attempts += 1
        try:
            response = session.post(
                endpoint,
                data={"data": query},
                timeout=(10, 55 if endpoint_index==0 else 28),
            )
        except requests.RequestException as exc:
            reason = type(exc).__name__ + ": " + str(exc)[:130]
            messages.append(urlparse(endpoint).hostname + " " + reason)
            log("  Overpass source unreachable: " + reason)
            if health is not None:
                health[endpoint]=time.monotonic()+(
                    1200 if isinstance(exc,requests.Timeout) else 300)
            continue
        status = response.status_code
        if status == 429:
            seconds = _retry_after(response)
            log("  Overpass rate-limited the request; no endpoint rotation after HTTP 429.")
            return CountyDiscoveryResult(
                "rate limited", endpoint=endpoint, http_status=429,
                message="HTTP 429. Retry after {} seconds.".format(seconds),
                retry_after_seconds=seconds, attempts=attempts)
        if status in RETRYABLE:
            messages.append(urlparse(endpoint).hostname + " HTTP " + str(status))
            log("  Overpass busy (HTTP {}); trying documented fallback.".format(status))
            if health is not None:
                health[endpoint]=time.monotonic()+300
            if endpoint != endpoints[-1]:
                sleep(2)
            continue
        if status != 200:
            return CountyDiscoveryResult(
                "source error", endpoint=endpoint, http_status=status,
                message="Unexpected source response HTTP {}.".format(status),
                attempts=attempts)
        try:
            parsed = response.json()
            dealers = parse_county_response(parsed, county)
        except (ValueError, TypeError, KeyError) as exc:
            messages.append(urlparse(endpoint).hostname + " invalid JSON: " + str(exc)[:80])
            log("  Overpass response did not contain valid dealer elements.")
            continue
        outcome = "completed with candidates" if dealers else "completed empty"
        if health is not None:
            health.pop(endpoint,None)
        log("  {} source-backed OSM candidate records from {}".format(
            len(dealers), urlparse(endpoint).hostname))
        return CountyDiscoveryResult(
            outcome, dealers=dealers, endpoint=endpoint, http_status=status,
            message="Valid OpenStreetMap county query. Dealer licenses unverified.",
            attempts=attempts)
    return CountyDiscoveryResult(
        "source unavailable", message="; ".join(messages)[-400:],
        attempts=attempts)
