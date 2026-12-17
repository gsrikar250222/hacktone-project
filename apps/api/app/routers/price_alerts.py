"""Price alerts: a farmer (or buyer) asks to be told when a crop's mandi price reaches a target.

Checked by the jobs loop (`check_price_alerts`) after prices arrive, whichever way they arrive (nightly
sync, the office-PC sync writing to the database, or an admin sync). One notification per new price date
that meets the target, so an alert never repeats for the same day's price.
"""
from __future__ import annotations

from datetime import timedelta

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..deps import client_ip, current_user
from ..models import MandiPrice, PriceAlert, User, utcnow
from ..services.audit import audit

router = APIRouter(prefix="/api/v1", tags=["price-alerts"])
MAX_ALERTS = 10
FRESH_DAYS = 3  # only prices from the last few days can trigger an alert


class AlertIn(BaseModel):
    commodity: str = Field(min_length=2, max_length=40)
    market: str | None = Field(default=None, max_length=80)
    targetPerKg: float = Field(gt=0, le=10000)


class AlertOut(BaseModel):
    id: str
    commodity: str
    market: str | None
    targetPerKg: float
    active: bool
    lastNotifiedAt: str | None
    lastNotifiedPerKg: float | None
    currentPerKg: float | None = None  # best fresh modal price that matches the alert
    currentMarket: str | None = None


async def _best(commodity: str, market: str | None) -> MandiPrice | None:
    q = [MandiPrice.meta.commodity == commodity, MandiPrice.date >= utcnow() - timedelta(days=FRESH_DAYS)]
    if market:
        q.append(MandiPrice.meta.market == market)
    return await MandiPrice.find(*q).sort(-MandiPrice.modalPrice, -MandiPrice.date).first_or_none()


async def _out(a: PriceAlert, with_current: bool = True) -> AlertOut:
    best = await _best(a.commodity, a.market) if with_current else None
    return AlertOut(id=str(a.id), commodity=a.commodity, market=a.market, targetPerKg=a.targetPerKg, active=a.active,
                    lastNotifiedAt=a.lastNotifiedAt.isoformat() if a.lastNotifiedAt else None,
                    lastNotifiedPerKg=a.lastNotifiedPerKg,
                    currentPerKg=round(best.modalPrice / 100, 2) if best else None,
                    currentMarket=best.meta.market if best else None)


@router.get("/price-alerts", response_model=list[AlertOut])
async def list_alerts(user: User = Depends(current_user)):
    rows = await PriceAlert.find(PriceAlert.userId == user.id, PriceAlert.active == True).sort(  # noqa: E712
        -PriceAlert.createdAt).to_list()
    return [await _out(a) for a in rows]


@router.post("/price-alerts", response_model=AlertOut, status_code=201)
async def create_alert(body: AlertIn, request: Request, user: User = Depends(current_user)):
    n = await PriceAlert.find(PriceAlert.userId == user.id, PriceAlert.active == True).count()  # noqa: E712
    if n >= MAX_ALERTS:
        raise HTTPException(409, f"You can keep up to {MAX_ALERTS} price alerts. Remove one first.")
    a = await PriceAlert(userId=user.id, commodity=body.commodity.strip(), market=(body.market or "").strip() or None,
                         targetPerKg=round(body.targetPerKg, 2)).insert()
    await audit(user.id, "price_alert.created", "price_alerts", a.id, after=body.model_dump(), ip=client_ip(request))
    await check_price_alerts([a])  # the price may already be there
    return await _out(await PriceAlert.get(a.id))


@router.delete("/price-alerts/{alert_id}", status_code=204)
async def delete_alert(alert_id: PydanticObjectId, request: Request, user: User = Depends(current_user)):
    res = await PriceAlert.get_pymongo_collection().update_one(
        {"_id": alert_id, "userId": user.id, "active": True}, {"$set": {"active": False, "updatedAt": utcnow()}})
    if res.modified_count == 0:
        raise HTTPException(404, "Alert not found")
    await audit(user.id, "price_alert.deleted", "price_alerts", alert_id, ip=client_ip(request))


async def check_price_alerts(alerts: list[PriceAlert] | None = None) -> int:
    """Notify every active alert whose target is met by a fresh price it has not been told about. Idempotent:
    the conditional update claims each (alert, price date) once, even with two workers."""
    from ..services.notify import notify
    if alerts is None:
        alerts = await PriceAlert.find(PriceAlert.active == True).to_list()  # noqa: E712
    sent = 0
    for a in alerts:
        best = await _best(a.commodity, a.market)
        if best is None:
            continue
        per_kg = round(best.modalPrice / 100, 2)
        if per_kg < a.targetPerKg:
            continue
        if a.lastNotifiedPriceDate and best.date <= a.lastNotifiedPriceDate:
            continue
        claim = {"_id": a.id, "active": True,
                 "$or": [{"lastNotifiedPriceDate": None}, {"lastNotifiedPriceDate": {"$lt": best.date}}]}
        res = await PriceAlert.get_pymongo_collection().update_one(
            claim, {"$set": {"lastNotifiedPriceDate": best.date, "lastNotifiedAt": utcnow(),
                             "lastNotifiedPerKg": per_kg, "updatedAt": utcnow()}})
        if res.modified_count == 0:
            continue
        where = best.meta.market
        await notify(a.userId, "price.alert", f"{a.commodity} reached ₹{per_kg:g}/kg",
                     f"{a.commodity} is ₹{per_kg:g}/kg at {where} mandi ({best.date:%d %b}). Your alert was ₹{a.targetPerKg:g}/kg.",
                     {"alertId": str(a.id), "market": where, "perKg": per_kg})
        sent += 1
    return sent
