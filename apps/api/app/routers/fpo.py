"""FPO dashboard: overview, cases, buyers (verify/suspend), farmers, transporters, reports, settings."""
from __future__ import annotations

import csv
import io
import re
from datetime import timedelta
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..deps import FPO_ROLES, client_ip, require_roles
from ..models import (
    Buyer,
    BuyerOffer,
    CostSettings,
    Farmer,
    Fpo,
    OrgBuyerLink,
    RescueCase,
    RescuePlan,
    Shipment,
    Transporter,
    User,
    utcnow,
)
from ..schemas import BuyerOut, CaseOut, FarmerOut, FpoSettingsOut, OfferOut, PlanOut
from ..services.audit import audit
from ..services.cases import case_out

router = APIRouter(prefix="/api/v1/fpo", tags=["fpo"])
fpo_user = require_roles(*FPO_ROLES)
fpo_admin = require_roles("fpo_admin", "super_admin")
DONE = ("accepted", "in_transit", "rescued")


def _scope(user: User, fpo_id: PydanticObjectId | None = None) -> dict:
    """Mongo filter limiting rows to the user's FPO (super admins may pass ?fpoId=)."""
    if user.role == "super_admin":
        return {"fpoId": fpo_id} if fpo_id else {}
    if not user.fpoId:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No FPO assigned to this account")
    return {"fpoId": user.fpoId}


class Kpis(BaseModel):
    netPaidToFarmers: float
    extraVsMandi: float
    kgRescued: float
    activeBuyers: int
    openCases: int
    noFeasiblePlan: int
    upliftPct: float


class DayPoint(BaseModel):
    day: str
    date: str
    rescued: float
    baseline: float


class Activity(BaseModel):
    at: str
    kind: str
    title: str
    body: str
    caseId: str | None = None


class LiveBuyer(BaseModel):
    id: str
    name: str
    city: str
    type: str
    lat: float
    lng: float


class Overview(BaseModel):
    fpoName: str | None
    kpis: Kpis
    weekly: list[DayPoint]
    liveCase: CaseOut | None
    buyers: list[LiveBuyer]
    activity: list[Activity]


@router.get("/overview", response_model=Overview)
async def overview(user: User = Depends(fpo_user), fpoId: PydanticObjectId | None = None):
    scope = _scope(user, fpoId)
    fpo = await Fpo.get(scope["fpoId"]) if scope.get("fpoId") else None
    cases = await RescueCase.find(scope).to_list()
    done_cases = [c for c in cases if c.status in DONE and c.activePlanId]
    plans = {p.id: p for p in await RescuePlan.find({"_id": {"$in": [c.activePlanId for c in done_cases]}}).to_list()}
    accepted = [plans[c.activePlanId] for c in done_cases if c.activePlanId in plans]
    net = sum(p.net for p in accepted)
    base = sum(p.baseline for p in accepted)

    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    weekly = []
    for d in range(6, -1, -1):
        start = today - timedelta(days=d)
        day_plans = [p for p in accepted if p.acceptedAt and start <= p.acceptedAt < start + timedelta(days=1)]
        weekly.append(DayPoint(day=start.strftime("%a"), date=start.date().isoformat(),
                               rescued=round(sum(p.net for p in day_plans) / 1000, 1),
                               baseline=round(sum(p.baseline for p in day_plans) / 1000, 1)))

    # The case that needs attention most: open plans first, then active deliveries; newest first.
    prio = {"plan_ready": 0, "searching": 1, "accepted": 2, "in_transit": 3}
    live = min((c for c in cases if c.status in prio and (c.activePlanId or c.status == "searching")),
               key=lambda c: (prio[c.status], -c.updatedAt.timestamp()), default=None)
    linked = await _links(scope.get("fpoId"), status_="verified") if scope.get("fpoId") else {}
    buyers = await Buyer.find({"_id": {"$in": list(linked)}, "status": "active"}).to_list()

    recent_plans = await RescuePlan.find({"caseId": {"$in": [c.id for c in cases]}}).sort(
        -RescuePlan.createdAt).limit(15).to_list()
    by_id = {c.id: c for c in cases}
    activity = []
    for p in recent_plans:
        c = by_id.get(p.caseId)
        kind = {"buyer_cancelled": "cancel", "new_offer": "offer"}.get(p.trigger, "plan")
        title = (f"{c.caseNo if c else 'Case'}: plan v{p.version}" +
                 (" after buyer cancelled" if p.trigger == "buyer_cancelled" else ""))
        body = f"{len(p.lines)} buyers · net ₹{p.net:,.0f}" if p.feasible else "No feasible recovery plan"
        activity.append(Activity(at=p.createdAt.isoformat(), kind=kind if p.feasible else "alert", title=title,
                                 body=body, caseId=str(p.caseId)))
    return Overview(
        fpoName=fpo.name if fpo else None,
        kpis=Kpis(netPaidToFarmers=net, extraVsMandi=net - base, kgRescued=sum(c.qtyKg for c in done_cases),
                  activeBuyers=len([b for b in buyers if b.type != "mandi"]),
                  openCases=len([c for c in cases if c.status in ("searching", "plan_ready", "draft")]),
                  noFeasiblePlan=len([c for c in cases if c.status == "no_feasible_plan"]),
                  upliftPct=round((net - base) / base * 100) if base else 0),
        weekly=weekly, liveCase=await case_out(live) if live else None,
        buyers=[LiveBuyer(id=str(b.id), name=b.businessName, city=b.city, type=b.type, lat=b.location.lat, lng=b.location.lng)
                for b in buyers],
        activity=activity)


class CasePage(BaseModel):
    items: list[CaseOut]
    total: int


@router.get("/cases", response_model=CasePage)
async def cases(user: User = Depends(fpo_user), status_: str | None = Query(None, alias="status"),
                crop: str | None = None, q: str | None = Query(None, max_length=60),
                skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), fpoId: PydanticObjectId | None = None):
    flt = _scope(user, fpoId)
    if status_:
        flt["status"] = status_
    if crop:
        flt["crop"] = crop
    if q:
        flt["caseNo"] = {"$regex": re.escape(q.upper())}
    total = await RescueCase.find(flt).count()
    rows = await RescueCase.find(flt).sort(-RescueCase.createdAt).skip(skip).limit(limit).to_list()
    return CasePage(items=[await case_out(c) for c in rows], total=total)


@router.get("/cases/{case_id}/plans", response_model=list[PlanOut])
async def case_plans(case_id: PydanticObjectId, user: User = Depends(fpo_user)):
    case = await RescueCase.find_one({"_id": case_id, **_scope(user)})
    if case is None:
        raise HTTPException(404, "Case not found")
    return [PlanOut.of(p) for p in await RescuePlan.find(RescuePlan.caseId == case.id).sort(-RescuePlan.version).to_list()]


class BuyerRow(BuyerOut):
    linkStatus: str | None = None  # this FPO's decision: pending | verified | suspended | None (not linked)
    openOffers: list[OfferOut] = []


async def _links(fpo_id: PydanticObjectId | None, status_: str | None = None) -> dict:
    flt: dict = {"fpoId": fpo_id}
    if status_:
        flt["status"] = status_
    return {lk.buyerId: lk for lk in await OrgBuyerLink.find(flt).to_list()}


def _row(b: Buyer, link: OrgBuyerLink | None, offers: list) -> BuyerRow:
    """`verified` and `status` are this FPO's view of the buyer, not a global flag."""
    row = BuyerRow.of(b, linkStatus=link.status if link else None, openOffers=offers)
    row.verified = bool(link and link.status == "verified")
    row.status = "suspended" if (b.status == "suspended" or (link and link.status == "suspended")) else "active"
    return row


@router.get("/buyers", response_model=list[BuyerRow])
async def buyers(user: User = Depends(fpo_user), verified: bool | None = None, type: str | None = None,
                 scope: Literal["linked", "unlinked"] = "linked", fpoId: PydanticObjectId | None = None):
    """Buyers this FPO works with (with their open offers), or `scope=unlinked`: businesses that registered
    but this FPO has not reviewed yet (no offers or prices shown). Never another FPO's decisions."""
    fpo_id = _scope(user, fpoId).get("fpoId")
    if fpo_id is None:
        raise HTTPException(400, "Pass fpoId")
    links = await _links(fpo_id)
    flt: dict = {"_id": {"$in": list(links)}} if scope == "linked" else {"_id": {"$nin": list(links)}}
    if type:
        flt["type"] = type
    rows = await Buyer.find(flt).sort(-Buyer.createdAt).to_list()
    if verified is not None:
        rows = [b for b in rows if (links.get(b.id) is not None and links[b.id].status == "verified") == verified]
    offers = []
    if scope == "linked":
        offers = await BuyerOffer.find({"buyerId": {"$in": [b.id for b in rows]}, "status": "open"}).to_list()
    return [_row(b, links.get(b.id), [OfferOut.of(o) for o in offers if o.buyerId == b.id]) for b in rows]


class BuyerAction(BaseModel):
    action: Literal["verify", "unverify", "suspend", "reinstate"]
    note: str | None = Field(default=None, max_length=300)
    evidence: str | None = Field(default=None, max_length=500)
    creditTermsDays: int | None = Field(default=None, ge=0, le=90)


@router.post("/buyers/{buyer_id}", response_model=BuyerRow)
async def buyer_action(buyer_id: PydanticObjectId, body: BuyerAction, request: Request, user: User = Depends(fpo_admin),
                       fpoId: PydanticObjectId | None = None):
    """Verify / suspend a buyer FOR THIS FPO ONLY. Verification needs written evidence (field visit, GSTIN or
    FSSAI check, trial order). A super admin acting without fpoId changes the platform-wide record."""
    b = await Buyer.get(buyer_id)
    if b is None:
        raise HTTPException(404, "Buyer not found")
    if user.role == "super_admin" and fpoId is None:
        before = {"verified": b.verified, "status": b.status}
        if body.action in ("verify", "unverify"):
            b.verified, b.verifiedBy = body.action == "verify", user.id if body.action == "verify" else None
        else:
            b.status = "suspended" if body.action == "suspend" else "active"
        await b.save()
        await audit(user.id, f"buyer.platform_{body.action}", "buyers", b.id, before,
                    {"verified": b.verified, "status": b.status, "note": body.note}, client_ip(request))
        return _row(b, None, [])
    fpo_id = _scope(user, fpoId)["fpoId"]
    if body.action == "verify" and not body.evidence:
        raise HTTPException(422, "Record the verification evidence (field visit, GSTIN/FSSAI check, trial order)")
    new_status = {"verify": "verified", "unverify": "pending", "suspend": "suspended", "reinstate": "verified"}[body.action]
    link = await OrgBuyerLink.find_one(OrgBuyerLink.fpoId == fpo_id, OrgBuyerLink.buyerId == b.id)
    before = link.model_dump(mode="json") if link else None
    if link is None:
        link = OrgBuyerLink(fpoId=fpo_id, buyerId=b.id)
    link.status, link.decidedBy, link.decidedAt = new_status, user.id, utcnow()
    if body.evidence:
        link.evidence = body.evidence
    if body.creditTermsDays is not None:
        link.creditTermsDays = body.creditTermsDays
    await link.save()
    await audit(user.id, f"buyer.{body.action}", "org_buyer_links", link.id, before,
                {**link.model_dump(mode="json"), "note": body.note}, client_ip(request))
    return _row(b, link, [])


class MembershipAction(BaseModel):
    action: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=300)


@router.post("/farmers/{farmer_id}/membership", response_model=FarmerOut)
async def farmer_membership(farmer_id: PydanticObjectId, body: MembershipAction, request: Request,
                            user: User = Depends(fpo_admin)):
    """Approve or reject a farmer who asked to join this FPO."""
    f = await Farmer.find_one({"_id": farmer_id, **_scope(user)})
    if f is None:
        raise HTTPException(404, "Farmer not found")
    before = {"membershipStatus": f.membershipStatus}
    f.membershipStatus = "approved" if body.action == "approve" else "rejected"
    f.membershipDecidedBy = user.id
    await f.save()
    await audit(user.id, f"farmer.membership_{body.action}", "farmers", f.id, before,
                {"membershipStatus": f.membershipStatus, "note": body.note}, client_ip(request))
    u = await User.get(f.userId)
    return FarmerOut.of(f, name=u.name if u else None, phone=u.phone if u else None)


@router.get("/farmers", response_model=list[FarmerOut])
async def farmers(user: User = Depends(fpo_user), fpoId: PydanticObjectId | None = None):
    rows = await Farmer.find(_scope(user, fpoId)).to_list()
    users = {u.id: u for u in await User.find({"_id": {"$in": [f.userId for f in rows]}}).to_list()}
    return [FarmerOut.of(f, name=users[f.userId].name if f.userId in users else None,
                         phone=users[f.userId].phone if f.userId in users else None) for f in rows]


@router.get("/transporters")
async def transporters(user: User = Depends(fpo_user)):
    rows = await Transporter.find(_scope(user) if user.role != "super_admin" else {}).to_list()
    return [{"id": str(t.id), "name": t.name, "vehicleType": t.vehicleType, "capacityKg": t.capacityKg,
             "ratePerKm": t.ratePerKm, "available": t.available} for t in rows]


@router.get("/reports.csv")
async def report_csv(user: User = Depends(fpo_user), days: int = Query(30, ge=1, le=366)):
    flt = {**_scope(user), "createdAt": {"$gte": utcnow() - timedelta(days=days)}}
    rows = await RescueCase.find(flt).sort(-RescueCase.createdAt).to_list()
    plans = {p.id: p for p in await RescuePlan.find({"_id": {"$in": [c.activePlanId for c in rows if c.activePlanId]}}).to_list()}
    ships = await Shipment.find({"caseId": {"$in": [c.id for c in rows]}}).to_list()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["caseNo", "createdAt", "crop", "qtyKg", "reason", "status", "planVersion", "solver", "net", "baseline",
                "extra", "upliftPct", "buyers", "shipmentsDelivered", "isDemo"])
    for c in rows:
        p = plans.get(c.activePlanId)
        w.writerow([c.caseNo, c.createdAt.isoformat(), c.crop, c.qtyKg, c.reason, c.status,
                    p.version if p else "", p.solver if p else "", p.net if p else "", p.baseline if p else "",
                    p.extra if p else "", p.upliftPct if p else "", len(p.lines) if p else 0,
                    len([s for s in ships if s.caseId == c.id and s.status == "delivered"]), c.isDemo])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="harvest-rescue-{days}d.csv"'})


@router.get("/settings", response_model=FpoSettingsOut)
async def get_settings_(user: User = Depends(fpo_user)):
    fpo = await Fpo.get(_scope(user).get("fpoId")) if user.fpoId else None
    if fpo is None:
        raise HTTPException(404, "FPO not found")
    return FpoSettingsOut(fpoId=str(fpo.id), name=fpo.name, settings=fpo.settings)


@router.put("/settings", response_model=FpoSettingsOut)
async def put_settings(body: CostSettings, request: Request, user: User = Depends(fpo_admin)):
    fpo = await Fpo.get(user.fpoId) if user.fpoId else None
    if fpo is None:
        raise HTTPException(404, "FPO not found")
    before = fpo.settings.model_dump()
    fpo.settings = body
    await fpo.save()
    await audit(user.id, "fpo.settings_updated", "fpos", fpo.id, before, body.model_dump(), client_ip(request))
    return FpoSettingsOut(fpoId=str(fpo.id), name=fpo.name, settings=fpo.settings)


@router.get("/harvest-calendar")
async def harvest_calendar(user: User = Depends(require_roles(*FPO_ROLES)), crop: str | None = None,
                           start: str = Query(..., alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                           end: str = Query(..., alias="to", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                           fpoId: PydanticObjectId | None = None):
    """Members' planned harvests per day (their estimates) next to real open buyer demand."""
    from datetime import date as _date

    from ..services.harvest import fpo_calendar
    fpo_id = fpoId if user.role == "super_admin" and fpoId else user.fpoId
    if fpo_id is None:
        raise HTTPException(403, "No FPO assigned to this account")
    try:
        a, b = _date.fromisoformat(start), _date.fromisoformat(end)
    except ValueError:
        raise HTTPException(422, "Not a real date") from None
    if b < a or (b - a).days > 92:
        raise HTTPException(422, "Pick a range of at most 92 days")
    return await fpo_calendar(fpo_id, start, end, crop)


def _finance_fpo(user: User, fpoId: PydanticObjectId | None) -> PydanticObjectId:
    fpo_id = fpoId if user.role == "super_admin" and fpoId else user.fpoId
    if fpo_id is None:
        raise HTTPException(403, "No FPO assigned to this account")
    return fpo_id


def _check_range(start: str | None, end: str | None) -> None:
    from datetime import date as _date
    try:
        a = _date.fromisoformat(start) if start else None
        b = _date.fromisoformat(end) if end else None
    except ValueError:
        raise HTTPException(422, "Not a real date") from None
    if a and b and b < a:
        raise HTTPException(422, "'from' is after 'to'")


@router.get("/finance/summary")
async def finance_summary(user: User = Depends(require_roles(*FPO_ROLES)),
                          start: str | None = Query(None, alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                          end: str | None = Query(None, alias="to", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                          fpoId: PydanticObjectId | None = None):
    """FPO money at a glance: settled sales, receipts, receivables aging, by crop and buyer, monthly trend,
    reconciliation status (actual), and accepted-but-unsettled loads (estimate)."""
    from ..services.fpo_finance import summary
    _check_range(start, end)
    return await summary(_finance_fpo(user, fpoId), start, end)


@router.get("/finance/export.csv")
async def finance_export(user: User = Depends(require_roles("fpo_admin", "super_admin")),
                         start: str | None = Query(None, alias="from", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                         end: str | None = Query(None, alias="to", pattern=r"^\d{4}-\d{2}-\d{2}$"),
                         fpoId: PydanticObjectId | None = None):
    """Ledger journals of the period, one line per journal line (for the FPO's accountant)."""
    from datetime import UTC
    from datetime import date as _date
    from datetime import datetime as _dt
    from datetime import time as _time

    from ..models import LedgerJournal
    _check_range(start, end)
    fpo_id = _finance_fpo(user, fpoId)
    flt: dict = {"fpoId": fpo_id}
    rng = {}
    if start:
        rng["$gte"] = _dt.combine(_date.fromisoformat(start), _time.min, UTC)
    if end:
        rng["$lte"] = _dt.combine(_date.fromisoformat(end), _time.max, UTC)
    if rng:
        flt["postedAt"] = rng
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["postedAt", "journalId", "kind", "sourceKey", "account", "party", "debitPaise", "creditPaise", "memo",
                "narrative"])
    async for j in LedgerJournal.find(flt).sort("postedAt"):
        for ln in j.lines:
            w.writerow([j.postedAt.isoformat(), str(j.id), j.kind, j.sourceKey, ln.account, ln.party, ln.debitPaise,
                        ln.creditPaise, _csv_safe(ln.memo or ""), _csv_safe(j.narrative)])
    await audit(user.id, "finance.exported", "ledger_journals", str(fpo_id), after={"from": start, "to": end})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=fpo-ledger.csv"})


def _csv_safe(v: str) -> str:
    """Stop spreadsheet formula injection from free-text fields."""
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


@router.get("/farmers/performance")
async def farmers_performance(user: User = Depends(require_roles(*FPO_ROLES)),
                              sort: Literal["score", "earnings", "lots", "name"] = "score",
                              fpoId: PydanticObjectId | None = None):
    """Member farmers' lots, earnings and guidance score, to see who needs support. Not a ranking for buyers
    or the planner, and never a reason to penalise a farmer."""
    from ..services.performance import DISCLAIMER, farmer_metrics
    fpo_id = _finance_fpo(user, fpoId)
    rows = [await farmer_metrics(f) for f in await Farmer.find(Farmer.fpoId == fpo_id).limit(500).to_list()]
    key = {"score": lambda r: -(r["score"]["score"] if r["score"]["score"] is not None else -1),
           "earnings": lambda r: -r["earnings"]["settledNetPaise"], "lots": lambda r: -r["lots"]["reported"],
           "name": lambda r: (r["name"] or "").lower()}[sort]
    rows.sort(key=key)
    scored = [r["score"]["score"] for r in rows if r["score"]["score"] is not None]
    return {"farmers": rows, "disclaimer": DISCLAIMER,
            "totals": {"farmers": len(rows), "lotsReported": sum(r["lots"]["reported"] for r in rows),
                       "lotsRescued": sum(r["lots"]["rescued"] for r in rows),
                       "settledNetPaise": sum(r["earnings"]["settledNetPaise"] for r in rows),
                       "medianScore": sorted(scored)[len(scored) // 2] if scored else None,
                       "needSupport": sum(1 for s in scored if s < 50)}}


@router.get("/farmers/{farmer_id}/performance")
async def farmer_performance(farmer_id: PydanticObjectId, user: User = Depends(require_roles(*FPO_ROLES))):
    from ..services.performance import farmer_metrics
    f = await Farmer.get(farmer_id)
    if f is None or (user.role != "super_admin" and f.fpoId != user.fpoId):
        raise HTTPException(404, "Farmer not found")
    return await farmer_metrics(f)
