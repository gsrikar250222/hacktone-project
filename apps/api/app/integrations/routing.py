"""Road distances from the farm to each buyer.

  haversine  straight line x the FPO's road factor (default; no network)
  osrm       OSRM table service (self-hosted or the public demo server)
  ors        OpenRouteService matrix API (needs ORS_API_KEY)
Any destination the router cannot reach falls back to haversine, and the plan snapshot records which
method produced each distance.
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

from .http import http

log = logging.getLogger("harvest.routing")


class Router(Protocol):
    name: str

    async def road_km(self, origin: dict, dests: list[dict]) -> list[float | None]: ...


class HaversineRouter:
    name = "haversine"

    async def road_km(self, origin, dests):
        return [None] * len(dests)  # None = use the engine's haversine x road factor


class FakeRouter:
    name = "fake"

    def __init__(self, km: list[float | None]) -> None:
        self.km = km

    async def road_km(self, origin, dests):
        return self.km[: len(dests)]


def _coords(points: list[dict]) -> str:
    return ";".join(f"{p['lng']:.6f},{p['lat']:.6f}" for p in points)


class OsrmRouter:
    name = "osrm"

    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None) -> None:
        self.base, self.client = base_url.rstrip("/"), client

    async def road_km(self, origin, dests):
        if not dests:
            return []
        url = f"{self.base}/table/v1/driving/{_coords([origin, *dests])}"
        try:
            async with http(self.client, timeout=8) as c:
                r = await c.get(url, params={"sources": "0", "annotations": "distance"})
            body = r.json()
            if r.status_code != 200 or body.get("code") != "Ok":
                raise ValueError(body.get("message", r.status_code))
            row = body["distances"][0][1:]
        except Exception as e:  # routing is best effort
            log.warning("osrm failed: %s", e)
            return [None] * len(dests)
        return [round(m / 1000, 1) if m is not None else None for m in row]


class OrsRouter:
    name = "ors"
    URL = "https://api.openrouteservice.org/v2/matrix/driving-car"

    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        self.key, self.client = api_key, client

    async def road_km(self, origin, dests):
        if not dests:
            return []
        body = {"locations": [[p["lng"], p["lat"]] for p in [origin, *dests]], "sources": [0],
                "destinations": list(range(1, len(dests) + 1)), "metrics": ["distance"], "units": "km"}
        try:
            async with http(self.client, timeout=8) as c:
                r = await c.post(self.URL, json=body, headers={"Authorization": self.key})
            if r.status_code != 200:
                raise ValueError(r.status_code)
            row = r.json()["distances"][0]
        except Exception as e:
            log.warning("ors failed: %s", e)
            return [None] * len(dests)
        return [round(km, 1) if km is not None else None for km in row]


_router: Router | None = None


def get_router() -> Router:
    global _router
    if _router is None:
        from ..config import get_settings
        s = get_settings()
        if s.routing_provider == "osrm":
            _router = OsrmRouter(s.osrm_url)
        elif s.routing_provider == "ors":
            if not s.ors_api_key:
                raise RuntimeError("ORS_API_KEY is not set")
            _router = OrsRouter(s.ors_api_key)
        else:
            _router = HaversineRouter()
    return _router


def set_router(r: Router) -> None:
    global _router
    _router = r
