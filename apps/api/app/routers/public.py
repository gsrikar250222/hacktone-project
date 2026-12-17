"""Unauthenticated endpoints: health, engine preview (landing sliders / demo), prices, impact counters."""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import db as dbmod
from .. import engine
from ..deps import client_ip
from ..models import RescueCase, RescuePlan
from ..services.prices import price_series

router = APIRouter()


@router.get("/healthz", tags=["health"])
async def healthz():
    return {"status": "ok"}


@router.get("/readyz", tags=["health"])
async def readyz():
    try:
        await dbmod.client().admin.command("ping")
    except Exception as e:
        raise HTTPException(503, f"database unavailable: {type(e).__name__}") from e
    return {"status": "ready"}


# ── Engine preview: same inputs/outputs as apps/api/tests/fixtures/js_engine/engine.js ──────
class LatLng(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class GradeSplit(BaseModel):
    A: float = Field(ge=0, le=100)
    B: float = Field(ge=0, le=100)
    C: float = Field(ge=0, le=100)


class Lot(BaseModel):
    crop: str = "Tomato"
    qtyKg: float = Field(gt=0, le=1_000_000)
    gradeSplit: GradeSplit
    location: LatLng
    hoursLeft: float = Field(ge=0, le=24 * 30)


class EngineBuyer(BaseModel):
    id: str
    name: str
    type: Literal["retail", "hotel", "processor", "storage", "mandi", "exporter"]
    location: LatLng
    prices: dict[Literal["A", "B", "C"], float]
    capacityKg: float = Field(ge=0)
    receiveHours: float = Field(ge=0)
    status: str = "confirmed"


class PreviewRequest(BaseModel):
    lot: Lot
    buyers: list[EngineBuyer] = Field(max_length=25)  # public and unauthenticated: keep each run cheap
    baselinePrice: float = Field(default=3, ge=0)
    solver: Literal["greedy", "ortools", "cpsat"] = "greedy"


_PREVIEW_HITS: dict[tuple[str, int], int] = {}
PREVIEW_PER_MINUTE = 60


def _preview_allowed(ip: str) -> bool:
    """Per-instance fixed window (the endpoint is stateless, so no database round-trip is needed)."""
    window = int(time.time()) // 60
    if len(_PREVIEW_HITS) > 10_000:
        _PREVIEW_HITS.clear()
    n = _PREVIEW_HITS[(ip, window)] = _PREVIEW_HITS.get((ip, window), 0) + 1
    return n <= PREVIEW_PER_MINUTE


@router.post("/api/v1/engine/preview", tags=["engine"])
async def engine_preview(req: PreviewRequest, request: Request):
    """Stateless DARE run on caller-supplied data (used by /demo and the landing sliders). Nothing is stored.
    Unauthenticated, so it is rate-limited per IP and capped at 25 buyers."""
    if not _preview_allowed(client_ip(request) or "unknown"):
        raise HTTPException(429, "Too many previews; try again in a minute")
    return engine.solve(req.lot.model_dump(), [b.model_dump() for b in req.buyers], req.baselinePrice,
                        solver=req.solver)


@router.get("/api/v1/prices", tags=["prices"])
async def prices(commodity: str = Query("Tomato", max_length=40), market: str | None = Query(None, max_length=80),
                 days: int = Query(7, ge=1, le=90)):
    rows = await price_series(commodity, market, days)
    return {
        "commodity": commodity, "unit": "Rs/Quintal",
        "lastUpdated": max((r.ingestedAt for r in rows), default=None),
        "items": [{"date": r.date, "market": r.meta.market, "district": r.meta.district,
                   "modalPrice": r.modalPrice, "minPrice": r.minPrice, "maxPrice": r.maxPrice,
                   "source": r.source} for r in rows],
    }


@router.get("/api/v1/public/impact", tags=["public"])
async def impact(includeDemo: bool = False):
    """Live counters for the Impact page. Demo records are excluded unless asked for."""
    match = {} if includeDemo else {"isDemo": {"$ne": True}}
    rescued = await RescueCase.find({**match, "status": "rescued"}).to_list()
    case_ids = [c.activePlanId for c in rescued if c.activePlanId]
    plans = await RescuePlan.find({"_id": {"$in": case_ids}}).to_list()
    return {
        "casesRescued": len(rescued),
        "kgSaved": sum(c.qtyKg for c in rescued),
        "rupeesRecovered": sum(p.net for p in plans),
        "extraOverMandi": sum(p.extra for p in plans),
        "totalCases": await RescueCase.find(match).count(),
    }
