"""Server-side OpenStreetMap / Overpass lookup for nearby real-world places.

Used as a fallback when the curated store has nothing in range (e.g. outside seeded coverage),
so "Find your people" returns real nearby groups anywhere. Doing this server-side avoids the
browser's CORS and rate-limit issues and keeps one code path. Results are clearly marked with
``provenance="osm"`` and ``verified=False`` — they are public map data, not vetted listings.
"""

from __future__ import annotations

import logging
import math

import httpx

log = logging.getLogger("cc.overpass")

# Several public endpoints — some WAF-block or rate-limit server-side requests, so we try them
# in order and take the first that answers.
_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
_TIMEOUT = 15.0
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (ConnectionCheck; community finder)",
    "Accept": "application/json, */*",
}

_CATEGORY_BY_TAG = {
    "sports_centre": "sport",
    "social_centre": "community",
    "community_centre": "community",
    "club": "hobby",
    "library": "library",
}


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def fetch_nearby(lat: float, lon: float, radius_km: float, limit: int = 8) -> list[dict]:
    """Return nearby community/club/leisure places from Overpass, nearest first.

    Returns an empty list on any error (network, timeout, no results) so the caller can
    degrade gracefully.
    """
    radius_m = int(min(radius_km, 25) * 1000)
    query = (
        "[out:json][timeout:12];("
        f'node["leisure"~"^(sports_centre|social_centre)$"](around:{radius_m},{lat},{lon});'
        f'node["amenity"~"^(community_centre|social_centre|library)$"](around:{radius_m},{lat},{lon});'
        f'node["club"](around:{radius_m},{lat},{lon});'
        ");out center 30;"
    )
    elements = None
    for endpoint in _ENDPOINTS:
        try:
            with httpx.Client(timeout=_TIMEOUT, headers=_HEADERS, follow_redirects=True) as client:
                resp = client.post(endpoint, data={"data": query})
            if resp.status_code == 200:
                elements = resp.json().get("elements", [])
                break
            log.info("overpass %s → HTTP %s", endpoint, resp.status_code)
        except Exception as exc:  # noqa: BLE001 — try the next endpoint
            log.info("overpass %s failed: %s", endpoint, exc)
    if elements is None:  # every endpoint failed → graceful empty result
        return []

    listings: list[dict] = []
    for el in elements:
        tags = el.get("tags") or {}
        name = tags.get("name")
        elat, elon = el.get("lat"), el.get("lon")
        if not name or elat is None or elon is None:
            continue
        category = "community"
        for key in ("leisure", "amenity", "club"):
            if key in tags and tags[key] in _CATEGORY_BY_TAG:
                category = _CATEGORY_BY_TAG[tags[key]]
                break
        listings.append(
            {
                "listing_id": f"osm-{el.get('id')}",
                "name": name,
                "category": category,
                "description": tags.get("description") or "Public place from OpenStreetMap.",
                "distance_km": round(_haversine_km(lat, lon, elat, elon), 2),
                "cost": "varies",
                "age_policy": "all_ages",
                "accessibility": [],
                "group_size": "any",
                "schedule": tags.get("opening_hours", ""),
                "provenance": "osm",
                "verified": False,
                "last_verified": "",
                "score": 0.0,
            }
        )

    listings.sort(key=lambda x: x["distance_km"])
    return listings[:limit]
