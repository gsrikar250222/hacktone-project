"""Case creation and serialisation helpers shared by farmer and FPO routes."""
from __future__ import annotations

from datetime import timedelta

from beanie import PydanticObjectId
from fastapi import HTTPException, status

from .. import engine
from ..models import AiGrade, Farmer, GeoPoint, RescueCase, RescuePlan, User, utcnow
from ..schemas import CaseOut, PlanOut
from .plans import cost_settings_for, next_case_no
from .prices import baseline_for


async def create_case(farmer: Farmer, *, crop: str, qty_kg: float, reason: str, lat: float | None, lng: float | None,
                      ripeness: str, shade: bool, temp_c: float, hours_left: float | None, transcript: str | None,
                      grade: dict | None, is_demo: bool = False) -> RescueCase:
    location = GeoPoint.of(lat, lng) if lat is not None and lng is not None else farmer.location
    hours = hours_left if hours_left is not None else engine.spoilage_hours(ripeness, shade, temp_c)
    case = RescueCase(caseNo=await next_case_no(), farmerId=farmer.id, fpoId=farmer.fpoId, crop=crop, qtyKg=qty_kg,
                      reason=reason, location=location, ripeness=ripeness, transcript=transcript,
                      spoilageDeadline=utcnow() + timedelta(hours=hours), status="searching", isDemo=is_demo)
    if grade:
        case.aiGrade = AiGrade(**grade, model="farmer_manual", confidence=1.0, correctedByFarmer=True)
    settings = await cost_settings_for(case)
    case.baselinePricePerKg, case.baselineSource = await baseline_for(crop, settings)
    if case.baselinePricePerKg is None:
        case.status = "draft"  # no stored mandi price → cannot compare honestly; FPO must sync prices
    return await case.insert()


async def case_out(case: RescueCase, with_plan: bool = True) -> CaseOut:
    farmer = await Farmer.get(case.farmerId)
    user = await User.get(farmer.userId) if farmer else None
    plan = await RescuePlan.get(case.activePlanId) if (with_plan and case.activePlanId) else None
    return CaseOut.of(case, farmerName=user.name if user else None, village=farmer.village if farmer else None,
                      activePlan=PlanOut.of(plan) if plan else None)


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
