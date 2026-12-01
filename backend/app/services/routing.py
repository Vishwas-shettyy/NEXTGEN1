"""Road distance between two points (CODE.md §6.1, RULES.md §5.6).

OSRM `GET {OSRM_URL}/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=false`, timeout 5 s, cached.
If OSRM fails (timeout, HTTP error, no route) or OSRM_URL is empty → straight line × 1.3,
method="approx", shown to the user as "Approximate distance". No duration is invented for approx.
"""

import logging
import math
import time
from dataclasses import dataclass
from typing import Literal

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

TIMEOUT_S = 5.0
APPROX_FACTOR = 1.3
EARTH_RADIUS_KM = 6371.0088
# After an OSRM failure, skip OSRM for this long so one outage doesn't cost 5 s per pair.
FAILURE_COOLDOWN_S = 60.0

Method = Literal["osrm", "approx"]
Point = tuple[float, float]  # (lat, lon)


@dataclass(frozen=True)
class Route:
    km: float
    minutes: float | None  # None for approx: we don't guess a driving time
    method: Method


_cache: dict[tuple[float, float, float, float], Route] = {}
_osrm_down_until = 0.0


def clear_cache() -> None:
    global _osrm_down_until
    _cache.clear()
    _osrm_down_until = 0.0


def _http_client() -> httpx.Client:
    """Factory so tests can swap in an httpx.MockTransport."""
    return httpx.Client(timeout=TIMEOUT_S)


def haversine_km(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def approx_route(a: Point, b: Point) -> Route:
    return Route(km=round(haversine_km(a, b) * APPROX_FACTOR, 1), minutes=None, method="approx")


def _osrm(a: Point, b: Point, base_url: str) -> Route:
    url = f"{base_url.rstrip('/')}/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}"
    with _http_client() as client:
        res = client.get(url, params={"overview": "false"})
    res.raise_for_status()
    body = res.json()
    if body.get("code") != "Ok" or not body.get("routes"):
        raise ValueError(f"OSRM: {body.get('code')}")
    r = body["routes"][0]
    return Route(km=round(float(r["distance"]) / 1000, 1), minutes=round(float(r["duration"]) / 60, 1), method="osrm")


def road_route(a: Point, b: Point) -> Route:
    """Road distance a → b. Never raises: falls back to the approximate distance."""
    global _osrm_down_until
    key = (round(a[0], 5), round(a[1], 5), round(b[0], 5), round(b[1], 5))
    if key in _cache:
        return _cache[key]
    base_url = get_settings().osrm_url.strip()
    if not base_url or time.monotonic() < _osrm_down_until:
        return approx_route(a, b)
    try:
        route = _osrm(a, b, base_url)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("OSRM failed (%s); using approximate distance", exc)
        _osrm_down_until = time.monotonic() + FAILURE_COOLDOWN_S
        return approx_route(a, b)  # not cached: OSRM may be back next time
    _cache[key] = route
    return route
