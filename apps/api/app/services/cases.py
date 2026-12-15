"""Case creation and serialisation helpers shared by farmer and FPO routes."""
from __future__ import annotations

from datetime import timedelta

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from .. import engine
from ..models import AiGrade, CasePhoto, Farmer, GeoPoint, RescueCase, RescuePlan, User, utcnow
from ..schemas import CaseOut, PlanOut
from .plans import cost_settings_for, next_case_no
from .prices import baseline_for


async def create_case(farmer: Farmer, *, crop: str, qty_kg: float, reason: str, lat: float | None, lng: float | None,
                      ripeness: str, shade: bool, temp_c: float, hours_left: float | None, transcript: str | None,
                      grade: dict | None, is_demo: bool = False, voice: dict | None = None,
                      photos: list[dict] | None = None, client_draft_id: str | None = None,
                      details: dict | None = None) -> RescueCase:
    """`voice` / `photos` are verified upload-token claims (see routers/uploads.py)."""
    location = GeoPoint.of(lat, lng) if lat is not None and lng is not None else farmer.location
    hours = hours_left if hours_left is not None else engine.spoilage_hours(ripeness, shade, temp_c)
    case = RescueCase(caseNo=await next_case_no(), farmerId=farmer.id, fpoId=farmer.fpoId, crop=crop, qtyKg=qty_kg,
                      reason=reason, location=location, ripeness=ripeness, transcript=transcript,
                      spoilageDeadline=utcnow() + timedelta(hours=hours), status="searching", isDemo=is_demo,
                      clientDraftId=client_draft_id)
    case.aiGrade = merge_grade(grade, next((p["x"]["grade"] for p in photos or [] if p["x"].get("grade")), None))
    case.photos = [p["key"] for p in photos or []]
    case.photoMeta = [CasePhoto(key=p["key"], kind=p["x"].get("kind") or "other") for p in photos or []]
    for k, v in (details or {}).items():
        setattr(case, k, v)
    if voice:
        case.voiceNoteUrl = voice["key"]
        suggested = voice["x"].get("transcript")
        if suggested is not None or voice["x"].get("provider"):
            case.transcriptSource = {"provider": voice["x"].get("provider"), "model": voice["x"].get("model"),
                                     "suggested": suggested,
                                     "editedByFarmer": (transcript or "").strip() != (suggested or "").strip()}
    settings = await cost_settings_for(case)
    case.baselinePricePerKg, case.baselineSource = await baseline_for(crop, settings)
    if case.baselinePricePerKg is None:
        case.status = "draft"  # no stored mandi price → cannot compare honestly; FPO must sync prices
    return await case.insert()


def merge_grade(farmer: dict | None, ai: dict | None) -> AiGrade | None:
    """The farmer's split wins. If it matches the AI suggestion the grade is the model's; if it differs it is
    recorded as a correction, keeping the model's own numbers next to it."""
    if ai is None:
        return AiGrade(**farmer, model="farmer_manual", confidence=1.0, correctedByFarmer=True) if farmer else None
    split = {k: ai[k] for k in ("A", "B", "C")}
    if farmer is None or all(abs(farmer[k] - split[k]) <= 0.5 for k in split):
        return AiGrade(**split, model=ai["model"], confidence=ai["confidence"], notes=ai.get("notes"))
    return AiGrade(**farmer, model=ai["model"], confidence=ai["confidence"], notes=ai.get("notes"),
                   correctedByFarmer=True, suggested=split)


async def case_out(case: RescueCase, with_plan: bool = True) -> CaseOut:
    farmer = await Farmer.get(case.farmerId)
    user = await User.get(farmer.userId) if farmer else None
    plan = await RescuePlan.get(case.activePlanId) if (with_plan and case.activePlanId) else None
    from ..integrations.storage import sign_key
    out = CaseOut.of(case, farmerName=user.name if user else None, village=farmer.village if farmer else None,
                     activePlan=PlanOut.of(plan) if plan else None)
    out.voiceNoteUrl = sign_key(case.voiceNoteUrl)
    out.photos = [u for u in (sign_key(k) for k in case.photos) if u]
    out.photoMeta = [{"url": u, "kind": m.kind} for m in case.photoMeta if (u := sign_key(m.key))]
    return out


async def load_case_for(user: User, case_id: PydanticObjectId) -> RescueCase:
    """Row-level access: farmers see their own cases, FPO staff their FPO's, super admins all."""
    case = await RescueCase.get(case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if user.role == "super_admin":
        return case
    if user.role in ("fpo_admin", "fpo_staff") and user.fpoId and case.fpoId == user.fpoId:
        return case
    if user.role == "farmer":
        farmer = await Farmer.find_one(Farmer.userId == user.id)
        if farmer and case.farmerId == farmer.id:
            return case
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
