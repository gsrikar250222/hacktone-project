"""Farmer: report a stuck lot, get a plan, accept it, follow it."""
from __future__ import annotations

from typing import Any, Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator
from pymongo.errors import DuplicateKeyError

from ..config import get_settings
from ..deps import client_ip, current_farmer, current_user, require_roles
from ..models import AiGrade, Payment, RescueCase, RescuePlan, Shipment, User, Verification, utcnow
from ..schemas import CaseOut, PlanOut, ShipmentOut
from ..services import plans as plan_svc
from ..services.audit import audit
from ..services.cases import case_out, create_case, load_case_for
from ..services.simulator import WhatIfIn

router = APIRouter(prefix="/api/v1", tags=["cases"])


class GradeIn(BaseModel):
    A: float = Field(ge=0, le=100)
    B: float = Field(ge=0, le=100)
    C: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sum(self):
        if abs(self.A + self.B + self.C - 100) > 0.5:
            raise ValueError("A + B + C must add up to 100")
        return self


class CaseCreate(BaseModel):
    crop: str = Field(min_length=2, max_length=40)
    qtyKg: float = Field(gt=0, le=200_000)
    reason: Literal["buyer_cancelled", "price_crash", "unsold", "truck_breakdown", "other"]
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    ripeness: Literal["green", "turning", "ripe", "overripe"] = "ripe"
    shade: bool = True
    tempC: float = Field(default=32, ge=-10, le=55)
    hoursLeft: float | None = Field(default=None, gt=0, le=24 * 30)
    transcript: str | None = Field(default=None, max_length=4000)
    grade: GradeIn | None = None
    voiceToken: str | None = Field(default=None, max_length=4000)
    photoTokens: list[str] = Field(default_factory=list, max_length=6)
    # Listing details: optional; the app shows them on the review screen before the farmer confirms.
    variety: str | None = Field(default=None, max_length=60)
    harvestDate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    readyFrom: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    packaging: Literal["crates", "bags", "loose", "other"] | None = None
    expectedPricePerKg: float | None = Field(default=None, gt=0, le=1000)
    minPricePerKg: float | None = Field(default=None, gt=0, le=1000)
    notes: str | None = Field(default=None, max_length=500)
    extraction: dict[str, Any] | None = None
    # The farmer saw everything on the review screen and pressed "Confirm and send".
    confirmed: bool = False
    # Generated on the phone when the report is drafted; a retried or re-queued report returns the same case.
    clientDraftId: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class PaymentOut(BaseModel):
    id: str
    shipmentId: str
    amount: float
    amountPaise: int = 0
    receivedPaise: int = 0
    dueAt: str | None = None
    status: str
    method: str | None
    paidAt: str | None


class CaseDetail(BaseModel):
    case: CaseOut
    plans: list[PlanOut]
    shipments: list[ShipmentOut]
    payments: list[PaymentOut]


class AcceptOut(BaseModel):
    plan: PlanOut
    shipments: list[ShipmentOut]


def _clean_extraction(ext: dict, details: dict) -> dict:
    """Keep the record of which fields came from voice small and honest: field -> {evidence, editedByFarmer}."""
    out = {"provider": str(ext.get("provider", ""))[:40], "fields": {}}
    for name, f in list((ext.get("fields") or {}).items())[:20]:
        if not isinstance(f, dict):
            continue
        out["fields"][str(name)[:40]] = {"evidence": str(f.get("evidence", ""))[:200],
                                         "editedByFarmer": bool(f.get("editedByFarmer", False))}
    return out


@router.post("/cases", response_model=CaseOut, status_code=201)
async def post_case(body: CaseCreate, request: Request, fu=Depends(current_farmer)):
    user, farmer = fu
    if body.clientDraftId:
        existing = await RescueCase.find_one(RescueCase.farmerId == farmer.id, RescueCase.clientDraftId == body.clientDraftId)
        if existing:
            return await case_out(existing)
    if not body.confirmed:
        raise HTTPException(422, "Review the listing and confirm it before sending")
    from .uploads import verify_tokens
    voice, photos = verify_tokens(user, body.voiceToken, body.photoTokens)
    details = body.model_dump(include={"variety", "harvestDate", "readyFrom", "packaging", "expectedPricePerKg",
                                       "minPricePerKg", "notes"}, exclude_none=True)
    details["confirmedAt"] = utcnow()
    details["verification"] = Verification()
    if body.extraction:
        details["extraction"] = _clean_extraction(body.extraction, details)
    try:
        case = await create_case(farmer, voice=voice, photos=photos, crop=body.crop, qty_kg=body.qtyKg, reason=body.reason,
                                 lat=body.lat, lng=body.lng, ripeness=body.ripeness, shade=body.shade, temp_c=body.tempC,
                                 hours_left=body.hoursLeft, transcript=body.transcript,
                                 grade=body.grade.model_dump() if body.grade else None, client_draft_id=body.clientDraftId,
                                 details=details)
    except DuplicateKeyError:  # the same draft arrived twice at the same moment
        return await case_out(await RescueCase.find_one(RescueCase.farmerId == farmer.id,
                                                        RescueCase.clientDraftId == body.clientDraftId))
    await audit(user.id, "case.created", "rescue_cases", case.id, after=case, ip=client_ip(request))
    return await case_out(case)


@router.get("/cases", response_model=list[CaseOut])
async def my_cases(fu=Depends(current_farmer), limit: int = 50):
    _, farmer = fu
    rows = await RescueCase.find(RescueCase.farmerId == farmer.id).sort(-RescueCase.createdAt).limit(
        min(limit, 200)).to_list()
    return [await case_out(c) for c in rows]


@router.get("/cases/{case_id}", response_model=CaseDetail)
async def case_detail(case_id: PydanticObjectId, user: User = Depends(current_user)):
    case = await load_case_for(user, case_id)
    plans = await RescuePlan.find(RescuePlan.caseId == case.id).sort(-RescuePlan.version).to_list()
    ships = await Shipment.find(Shipment.caseId == case.id).sort(+Shipment.createdAt).to_list()
    pays = await Payment.find({"shipmentId": {"$in": [s.id for s in ships]}}).to_list()
    names = {ln.buyerId: ln.buyerName for p in plans for ln in p.lines}
    return CaseDetail(
        case=await case_out(case), plans=[PlanOut.of(p) for p in plans],
        shipments=[ShipmentOut.of(s, buyerName=names.get(s.buyerId), caseNo=case.caseNo) for s in ships],
        payments=[PaymentOut(id=str(p.id), shipmentId=str(p.shipmentId), amount=p.amount, amountPaise=p.amountPaise,
                             receivedPaise=p.receivedPaise, dueAt=p.dueAt.isoformat() if p.dueAt else None, status=p.status,
                             method=p.method, paidAt=p.paidAt.isoformat() if p.paidAt else None) for p in pays])


@router.patch("/cases/{case_id}/grade", response_model=CaseOut)
async def correct_grade(case_id: PydanticObjectId, body: GradeIn, request: Request, user: User = Depends(current_user)):
    """The farmer (or FPO staff) can correct the AI grade; the correction is recorded."""
    case = await load_case_for(user, case_id)
    if case.status not in ("draft", "searching", "plan_ready", "no_feasible_plan"):
        # After acceptance buyers have agreed to grade-specific kg; a change now goes through FPO weighing at
        # pickup (or a dispute), never a silent edit.
        raise HTTPException(409, f"Grade cannot be changed once the case is {case.status}")
    before = case.aiGrade.model_dump() if case.aiGrade else None
    case.aiGrade = AiGrade(**body.model_dump(), model=(case.aiGrade.model if case.aiGrade else "manual"),
                           confidence=case.aiGrade.confidence if case.aiGrade else 1.0, correctedByFarmer=True)
    await case.save()
    await audit(user.id, "case.grade_corrected", "rescue_cases", case.id, {"aiGrade": before},
                {"aiGrade": case.aiGrade.model_dump()}, client_ip(request))
    return await case_out(case)


@router.post("/cases/{case_id}/plan", response_model=PlanOut, status_code=201)
async def make_plan(case_id: PydanticObjectId, request: Request, solver: Literal["greedy", "ortools", "cpsat"] | None = None,
                    user: User = Depends(require_roles("farmer", "fpo_admin", "fpo_staff", "super_admin"))):
    case = await load_case_for(user, case_id)
    if case.status in ("in_transit", "rescued", "cancelled"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case is {case.status}")
    trigger = "initial" if case.activePlanId is None else "manual"
    plan = await plan_svc.build_plan(case, trigger=trigger, solver=solver or get_settings().default_solver)
    await audit(user.id, "plan.created", "rescue_plans", plan.id,
                after={"caseId": str(case.id), "version": plan.version, "net": plan.net, "feasible": plan.feasible},
                ip=client_ip(request))
    from ..realtime import publish_plan
    await publish_plan(case, plan)
    if plan.feasible and user.role != "farmer":  # staff found buyers: tell the farmer (app, push, WhatsApp)
        from ..services.events import farmer_user_id
        from ..services.notify import notify
        await notify(await farmer_user_id(case), "plan.ready", "Buyers found",
                     f"{case.caseNo}: ₹{plan.net:,.0f} for you. Review and accept.", {"caseId": str(case.id),
                                                                                    "version": plan.version})
    return PlanOut.of(plan)


@router.post("/cases/{case_id}/plans/{version}/accept", response_model=AcceptOut)
async def accept(case_id: PydanticObjectId, version: int, request: Request, fu=Depends(current_farmer)):
    user, _ = fu
    case = await load_case_for(user, case_id)
    plan, ships = await plan_svc.accept_plan(case, version)
    await audit(user.id, "plan.accepted", "rescue_plans", plan.id,
                after={"version": version, "shipments": [str(s.id) for s in ships]}, ip=client_ip(request))
    from ..realtime import publish_plan
    from ..services.events import on_accept
    await publish_plan(case, plan)
    await on_accept(case, ships)
    names = {ln.buyerId: ln.buyerName for ln in plan.lines}
    return AcceptOut(plan=PlanOut.of(plan),
                     shipments=[ShipmentOut.of(s, buyerName=names.get(s.buyerId), caseNo=case.caseNo) for s in ships])


@router.post("/cases/{case_id}/what-if")
async def what_if(case_id: PydanticObjectId, body: WhatIfIn,
                  user: User = Depends(require_roles("farmer", "fpo_admin", "fpo_staff", "super_admin"))):
    """DARE what-if: re-run the planner on this lot's real inputs with stated changes (wait, re-sort, sell less,
    a buyer drops out, a different price floor). Read-only: nothing is saved, booked or sent to buyers."""
    from ..services.ratelimit import hit
    from ..services.simulator import what_if as simulate
    case = await load_case_for(user, case_id)
    if case.status in ("in_transit", "rescued", "cancelled", "expired"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case is {case.status}")
    if not await hit("what_if", str(user.id), 20, 60):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many simulations in a minute; wait and try again")
    return await simulate(case, body)
