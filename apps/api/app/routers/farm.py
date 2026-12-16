"""Farmer's own farm records: expenses, profit (actual vs estimate), harvest calendar, performance, and the
compact offline bundle the app caches for low-signal villages."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from ..deps import client_ip, current_farmer
from ..models import Farmer, FarmExpense, RescueCase, utcnow
from ..services import money_view
from ..services.audit import audit

router = APIRouter(prefix="/api/v1/farm", tags=["farm"])
CATEGORIES = ("seed", "fertilizer", "pesticide", "labour", "irrigation", "machinery", "transport", "packaging",
              "land_lease", "storage", "other")
DateStr = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


# ── expenses ──────────────────────────────────────────────────────────────
class ExpenseIn(BaseModel):
    crop: str | None = Field(default=None, min_length=2, max_length=40)
    category: Literal["seed", "fertilizer", "pesticide", "labour", "irrigation", "machinery", "transport",
                      "packaging", "land_lease", "storage", "other"]
    amountPaise: int = Field(gt=0, le=10_000_000_00)
    spentOn: str = DateStr
    caseId: str | None = Field(default=None, pattern=r"^[0-9a-f]{24}$")
    note: str | None = Field(default=None, max_length=200)
    clientId: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class ExpensePatch(BaseModel):
    crop: str | None = Field(default=None, min_length=2, max_length=40)
    category: Literal["seed", "fertilizer", "pesticide", "labour", "irrigation", "machinery", "transport",
                      "packaging", "land_lease", "storage", "other"] | None = None
    amountPaise: int | None = Field(default=None, gt=0, le=10_000_000_00)
    spentOn: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = Field(default=None, max_length=200)


class ExpenseOut(BaseModel):
    id: str
    crop: str
    category: str
    amountPaise: int
    spentOn: str
    caseId: str | None
    caseNo: str | None = None
    note: str | None
    clientId: str | None
    createdAt: datetime


def _out(e: FarmExpense, case_no: str | None = None) -> ExpenseOut:
    return ExpenseOut(id=str(e.id), crop=e.crop, category=e.category, amountPaise=e.amountPaise, spentOn=e.spentOn,
                      caseId=str(e.caseId) if e.caseId else None, caseNo=case_no, note=e.note, clientId=e.clientId,
                      createdAt=e.createdAt)


def _check_date(d: str) -> None:
    try:
        day = date.fromisoformat(d)
    except ValueError:
        raise HTTPException(422, "Not a real date") from None
    if day > utcnow().date():
        raise HTTPException(422, "An expense cannot be in the future")
    if day.year < 2000:
        raise HTTPException(422, "Date is too old")


@router.post("/expenses", response_model=ExpenseOut, status_code=201)
async def add_expense(body: ExpenseIn, request: Request, fu=Depends(current_farmer)):
    """Record one cost. Retrying with the same clientId (offline queue) returns the first record."""
    user, farmer = fu
    if body.clientId:
        prior = await FarmExpense.find_one(FarmExpense.farmerId == farmer.id, FarmExpense.clientId == body.clientId)
        if prior:
            return _out(prior)
    _check_date(body.spentOn)
    case = None
    if body.caseId:
        case = await RescueCase.find_one(RescueCase.id == PydanticObjectId(body.caseId), RescueCase.farmerId == farmer.id)
        if case is None:
            raise HTTPException(404, "Lot not found")
    crop = body.crop or (case.crop if case else None)
    if not crop:
        raise HTTPException(422, "Say which crop this cost is for")
    if case and crop != case.crop:
        raise HTTPException(422, f"This lot is {case.crop}, not {crop}")
    e = FarmExpense(farmerId=farmer.id, crop=crop, category=body.category, amountPaise=body.amountPaise,
                    spentOn=body.spentOn, caseId=case.id if case else None, note=body.note, clientId=body.clientId,
                    enteredBy=user.id)
    try:
        await e.insert()
    except DuplicateKeyError:  # the same queued entry arrived twice at once
        return _out(await FarmExpense.find_one(FarmExpense.farmerId == farmer.id, FarmExpense.clientId == body.clientId))
    await audit(user.id, "expense.created", "farm_expenses", e.id, after=e, ip=client_ip(request))
    return _out(e, case.caseNo if case else None)


@router.get("/expenses", response_model=list[ExpenseOut])
async def list_expenses(fu=Depends(current_farmer), crop: str | None = None, caseId: PydanticObjectId | None = None,
                        start: str | None = Query(None, alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                        end: str | None = Query(None, alias="to", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                        limit: int = Query(200, ge=1, le=1000)):
    _, farmer = fu
    flt = _expense_filter(farmer, crop, caseId, start, end)
    rows = await FarmExpense.find(flt).sort([("spentOn", -1), ("createdAt", -1)]).limit(limit).to_list()
    nos = {c.id: c.caseNo for c in await RescueCase.find({"_id": {"$in": [r.caseId for r in rows if r.caseId]}}).to_list()}
    return [_out(r, nos.get(r.caseId)) for r in rows]


def _expense_filter(farmer: Farmer, crop, case_id, start, end) -> dict:
    flt: dict = {"farmerId": farmer.id, "deletedAt": None}
    if crop:
        flt["crop"] = crop
    if case_id:
        flt["caseId"] = case_id
    if start or end:
        flt["spentOn"] = {k: v for k, v in (("$gte", start), ("$lte", end)) if v}
    return flt


async def _mine(expense_id: PydanticObjectId, farmer: Farmer) -> FarmExpense:
    e = await FarmExpense.find_one(FarmExpense.id == expense_id, FarmExpense.farmerId == farmer.id,
                                   FarmExpense.deletedAt == None)  # noqa: E711
    if e is None:
        raise HTTPException(404, "Expense not found")
    return e


@router.patch("/expenses/{expense_id}", response_model=ExpenseOut)
async def edit_expense(expense_id: PydanticObjectId, body: ExpensePatch, request: Request, fu=Depends(current_farmer)):
    user, farmer = fu
    e = await _mine(expense_id, farmer)
    before = e.model_dump(mode="json")
    changes = body.model_dump(exclude_none=True)
    if "spentOn" in changes:
        _check_date(changes["spentOn"])
    if e.caseId and "crop" in changes:
        raise HTTPException(422, "This cost is tied to a lot; its crop follows the lot")
    for k, v in changes.items():
        setattr(e, k, v)
    await e.save()
    await audit(user.id, "expense.updated", "farm_expenses", e.id, before, e, client_ip(request))
    return _out(e)


@router.delete("/expenses/{expense_id}", status_code=204)
async def delete_expense(expense_id: PydanticObjectId, request: Request, fu=Depends(current_farmer)):
    user, farmer = fu
    e = await _mine(expense_id, farmer)
    e.deletedAt = utcnow()
    await e.save()
    await audit(user.id, "expense.deleted", "farm_expenses", e.id, ip=client_ip(request))


# ── profit ────────────────────────────────────────────────────────────────
async def profit_summary(farmer: Farmer, crop: str | None = None, start: str | None = None,
                         end: str | None = None) -> dict:
    """Actual = sale settlements in the ledger (after transport and commission) and payments confirmed
    received. Estimate = accepted loads not settled yet. Profit uses actual figures only."""
    case_flt: dict = {"farmerId": farmer.id}
    if crop:
        case_flt["crop"] = crop
    if start or end:
        rng = {}
        if start:
            rng["$gte"] = datetime.combine(date.fromisoformat(start), time.min, UTC)
        if end:
            rng["$lte"] = datetime.combine(date.fromisoformat(end), time.max, UTC)
        case_flt["createdAt"] = rng
    cases = await RescueCase.find(case_flt).to_list()
    case_ids = [c.id for c in cases]
    sett = await money_view.settlements({"caseId": {"$in": case_ids}}) if case_ids else \
        {"byShipment": {}, "totals": {"grossPaise": 0, "transportPaise": 0, "commissionPaise": 0, "farmerNetPaise": 0}}
    kg = await money_view.accepted_kg([PydanticObjectId(s) for s in sett["byShipment"]])
    money = await money_view.received({"farmerId": farmer.id, "caseId": {"$in": case_ids}}) if case_ids else \
        {"receivedPaise": 0, "outstandingPaise": 0, "overdue": []}
    est = await money_view.pipeline_estimate(case_ids)
    expenses = await FarmExpense.find(_expense_filter(farmer, crop, None, start, end)).to_list()

    by_cat: dict[str, int] = defaultdict(int)
    by_case_exp: dict[str, int] = defaultdict(int)
    for e in expenses:
        by_cat[e.category] += e.amountPaise
        if e.caseId:
            by_case_exp[str(e.caseId)] += e.amountPaise
    spent = sum(by_cat.values())
    net = sett["totals"]["farmerNetPaise"]
    sold_kg = sum(kg.values())

    per_case: dict[str, dict] = {}
    for sid, row in sett["byShipment"].items():
        cid = row["caseId"]
        pc = per_case.setdefault(cid, {"settledNetPaise": 0, "grossPaise": 0, "transportPaise": 0, "soldKg": 0})
        pc["settledNetPaise"] += row["farmerNetPaise"]
        pc["grossPaise"] += row["grossPaise"]
        pc["transportPaise"] += row["transportPaise"]
        pc["soldKg"] += kg.get(sid, 0)
    rows = []
    for c in sorted(cases, key=lambda c: c.createdAt, reverse=True):
        pc = per_case.get(str(c.id), {"settledNetPaise": 0, "grossPaise": 0, "transportPaise": 0, "soldKg": 0})
        exp = by_case_exp.get(str(c.id), 0)
        rows.append({"caseId": str(c.id), "caseNo": c.caseNo, "crop": c.crop, "status": c.status,
                     **pc, "expensesPaise": exp, "profitPaise": pc["settledNetPaise"] - exp})
    return {
        "filters": {"crop": crop, "from": start, "to": end},
        "actual": {
            "label": "Actual: from settled sales in the ledger and money you confirmed",
            "salesGrossPaise": sett["totals"]["grossPaise"], "transportPaise": sett["totals"]["transportPaise"],
            "commissionPaise": sett["totals"]["commissionPaise"], "settledNetPaise": net,
            "receivedPaise": money["receivedPaise"], "stillOwedPaise": money["outstandingPaise"],
            "soldKg": sold_kg, "expensesPaise": spent, "profitPaise": net - spent,
            "netPerKgPaise": round(net / sold_kg) if sold_kg else None,
            "costPerKgPaise": round(spent / sold_kg) if sold_kg else None,
            "breakEvenPerKgPaise": round(spent / sold_kg) if sold_kg else None,
            "marginPct": round((net - spent) / net * 100, 1) if net > 0 else None,
        },
        "estimate": {
            "label": "Estimate: accepted loads not delivered and settled yet. Not money received.",
            "netPaise": est["estimatedNetPaise"], "kg": est["estimatedKg"], "loads": est["loads"],
            "profitIfSettledPaise": net + est["estimatedNetPaise"] - spent,
        },
        "expensesByCategory": [{"category": k, "amountPaise": v} for k, v in sorted(by_cat.items(), key=lambda x: -x[1])],
        "cases": rows,
        "expenseCount": len(expenses),
    }


@router.get("/profit")
async def profit(fu=Depends(current_farmer), crop: str | None = None,
                 start: str | None = Query(None, alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                 end: str | None = Query(None, alias="to", pattern=r"^\d{4}-\d{2}-\d{2}$")):
    _, farmer = fu
    if start and end and start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "'from' is after 'to'")
    return await profit_summary(farmer, crop, start, end)


# ── harvest calendar ──────────────────────────────────────────────────────
class HarvestIn(BaseModel):
    crop: str = Field(min_length=2, max_length=40)
    variety: str | None = Field(default=None, max_length=60)
    areaAcres: float | None = Field(default=None, gt=0, le=1000)
    expectedQtyKg: int = Field(gt=0, le=500_000)
    windowStart: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    windowEnd: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = Field(default=None, max_length=200)
    clientId: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class HarvestPatch(BaseModel):
    expectedQtyKg: int | None = Field(default=None, gt=0, le=500_000)
    windowStart: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    windowEnd: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: Literal["planned", "harvested", "cancelled"] | None = None
    harvestedOn: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = Field(default=None, max_length=200)


def _check_window(start: str, end: str, *, allow_past: bool = False) -> None:
    from ..services.harvest import MAX_WINDOW_DAYS
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise HTTPException(422, "Not a real date") from None
    if b < a:
        raise HTTPException(422, "The window ends before it starts")
    if (b - a).days + 1 > MAX_WINDOW_DAYS:
        raise HTTPException(422, f"A harvest window can be at most {MAX_WINDOW_DAYS} days")
    today = utcnow().date()
    if not allow_past and b < today:
        raise HTTPException(422, "This window is already over")
    if (a - today).days > 366:
        raise HTTPException(422, "Plan at most a year ahead")


def _harvest_out(h, adv: dict | None = None) -> dict:
    return {"id": str(h.id), "crop": h.crop, "variety": h.variety, "areaAcres": h.areaAcres,
            "expectedQtyKg": h.expectedQtyKg, "windowStart": h.windowStart, "windowEnd": h.windowEnd,
            "status": h.status, "harvestedOn": h.harvestedOn, "caseId": str(h.caseId) if h.caseId else None,
            "note": h.note, "clientId": h.clientId, "isEstimate": True, "advice": adv}


@router.post("/harvests", status_code=201)
async def add_harvest(body: HarvestIn, request: Request, fu=Depends(current_farmer)):
    from ..models import HarvestPlan
    from ..services.harvest import advice
    user, farmer = fu
    if body.clientId:
        prior = await HarvestPlan.find_one(HarvestPlan.farmerId == farmer.id, HarvestPlan.clientId == body.clientId)
        if prior:
            return _harvest_out(prior, await advice(prior))
    _check_window(body.windowStart, body.windowEnd)
    h = HarvestPlan(farmerId=farmer.id, fpoId=farmer.fpoId, **body.model_dump())
    try:
        await h.insert()
    except DuplicateKeyError:
        h = await HarvestPlan.find_one(HarvestPlan.farmerId == farmer.id, HarvestPlan.clientId == body.clientId)
    await audit(user.id, "harvest.planned", "harvest_plans", h.id, after=h, ip=client_ip(request))
    return _harvest_out(h, await advice(h))


@router.get("/harvests")
async def list_harvests(fu=Depends(current_farmer), include: Literal["active", "all"] = "active"):
    from ..models import HarvestPlan
    from ..services.harvest import advice
    _, farmer = fu
    flt: dict = {"farmerId": farmer.id}
    if include == "active":
        flt["status"] = "planned"
        flt["windowEnd"] = {"$gte": utcnow().date().isoformat()}
    rows = await HarvestPlan.find(flt).sort("windowStart").limit(100).to_list()
    return [_harvest_out(h, await advice(h) if h.status == "planned" else None) for h in rows]


@router.patch("/harvests/{harvest_id}")
async def edit_harvest(harvest_id: PydanticObjectId, body: HarvestPatch, request: Request, fu=Depends(current_farmer)):
    from ..models import HarvestPlan
    from ..services.harvest import advice
    user, farmer = fu
    h = await HarvestPlan.find_one(HarvestPlan.id == harvest_id, HarvestPlan.farmerId == farmer.id)
    if h is None:
        raise HTTPException(404, "Harvest plan not found")
    before = h.model_dump(mode="json")
    ch = body.model_dump(exclude_none=True)
    if "windowStart" in ch or "windowEnd" in ch:
        _check_window(ch.get("windowStart", h.windowStart), ch.get("windowEnd", h.windowEnd), allow_past=True)
    if ch.get("status") == "harvested" and not ch.get("harvestedOn"):
        ch["harvestedOn"] = utcnow().date().isoformat()
    if "harvestedOn" in ch:
        _check_date(ch["harvestedOn"])
    for k, v in ch.items():
        setattr(h, k, v)
    await h.save()
    await audit(user.id, "harvest.updated", "harvest_plans", h.id, before, h, client_ip(request))
    return _harvest_out(h, await advice(h) if h.status == "planned" else None)


# ── performance ───────────────────────────────────────────────────────────
@router.get("/performance")
async def my_performance(fu=Depends(current_farmer)):
    """Your lots, earnings (ledger) and a guidance score with every component shown."""
    from ..services.performance import farmer_metrics
    return await farmer_metrics(fu[1])


# ── offline bundle ────────────────────────────────────────────────────────
@router.get("/offline-bundle")
async def offline_bundle(request: Request, fu=Depends(current_farmer)):
    """Everything the farmer app caches for offline use, in one small response: recent lots, 7-day prices for
    the farmer's crops, expenses, active harvest plans, profit and performance. Sends 304 when nothing
    changed since the app's last copy (If-None-Match), so a 2G refresh costs a few bytes."""
    import hashlib
    import json

    from fastapi.responses import JSONResponse, Response

    from ..models import Fpo, HarvestPlan, Notification
    from ..services.cases import case_out
    from ..services.harvest import advice
    from ..services.performance import farmer_metrics
    from ..services.prices import price_series
    user, farmer = fu
    cases = await RescueCase.find(RescueCase.farmerId == farmer.id).sort(-RescueCase.createdAt).limit(20).to_list()
    fpo = await Fpo.get(farmer.fpoId) if farmer.fpoId else None
    crops = (farmer.crops or ["Tomato"])[:5]
    prices = {}
    for crop in crops:
        rows = await price_series(crop, fpo.settings.baselineMarket if fpo else None, 7)
        prices[crop] = [{"date": r.date.date().isoformat(), "market": r.meta.market, "modalPrice": r.modalPrice,
                         "source": r.source} for r in rows]
    expenses = await FarmExpense.find(_expense_filter(farmer, None, None, None, None)).sort(
        [("spentOn", -1)]).limit(100).to_list()
    harvests = await HarvestPlan.find({"farmerId": farmer.id, "status": "planned",
                                       "windowEnd": {"$gte": utcnow().date().isoformat()}}).sort("windowStart").to_list()
    data = {
        "cases": [(await case_out(c)).model_dump(mode="json") for c in cases],
        "prices": prices,
        "expenses": [_out(e).model_dump(mode="json") for e in expenses],
        "harvests": [_harvest_out(h, await advice(h)) for h in harvests],
        "profit": await profit_summary(farmer),
        "performance": await farmer_metrics(farmer),
        "unreadNotifications": await Notification.find({"userId": user.id, "readAt": None}).count(),
    }
    body = json.dumps(data, sort_keys=True, default=str, separators=(",", ":"))
    etag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return JSONResponse({**json.loads(body), "generatedAt": utcnow().isoformat(), "etag": etag},
                        headers={"ETag": etag, "Cache-Control": "private, no-cache"})
