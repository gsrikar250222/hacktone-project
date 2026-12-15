"""Price negotiation: one counter-offer per buyer offer, from the farmer or FPO staff on a lot that offer serves.

Flow: the plan shows the farmer which buyer offers it uses. The farmer (or FPO staff, in staff-assisted mode)
asks one buyer for a higher price per grade with a note. The buyer accepts (the offer's prices become the
counter prices; DARE re-plans, and the farmer approves any new plan as usual) or declines. A counter can only ask
for more, never less, and nothing changes for the farmer until they accept a plan.
"""
from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, model_validator

from ..deps import client_ip, current_buyer, current_user
from ..models import Buyer, BuyerOffer, GradePrices, Notification, RescuePlan, User, utcnow
from ..schemas import OfferOut
from ..services.audit import audit
from ..services.cases import load_case_for

router = APIRouter(prefix="/api/v1", tags=["negotiation"])


class CounterIn(BaseModel):
    caseId: PydanticObjectId
    pricesPerKg: GradePrices
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _one(self):
        if all(v is None for v in self.pricesPerKg.model_dump().values()):
            raise ValueError("Ask a price for at least one grade")
        return self


@router.post("/offers/{offer_id}/counter", response_model=OfferOut)
async def counter(offer_id: PydanticObjectId, body: CounterIn, request: Request, user: User = Depends(current_user)):
    if user.role not in ("farmer", "fpo_admin", "fpo_staff", "super_admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the farmer or the FPO can counter an offer")
    case = await load_case_for(user, body.caseId)  # 404 unless it is my lot / my FPO's lot
    offer = await BuyerOffer.get(offer_id)
    if offer is None or offer.status != "open" or offer.crop != case.crop:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Open offer not found")
    plan = await RescuePlan.get(case.activePlanId) if case.activePlanId else None
    if plan is None or not any(ln.offerId == offer.id for ln in plan.lines):
        raise HTTPException(status.HTTP_409_CONFLICT, "This offer is not part of the lot's current plan")
    if case.status not in ("searching", "plan_ready", "no_feasible_plan"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"The lot is {case.status}; negotiate before accepting a plan")
    if offer.counter and offer.counter.get("status") == "open":
        raise HTTPException(status.HTTP_409_CONFLICT, "A counter-offer is already waiting for the buyer")
    cur = offer.pricesPerKg.model_dump()
    asked = body.pricesPerKg.model_dump()
    for g, v in asked.items():
        if v is not None and cur.get(g) is not None and v < cur[g]:
            raise HTTPException(422, f"Grade {g}: a counter can only ask for more than ₹{cur[g]}/kg")
    before = offer.counter
    offer.counter = {"pricesPerKg": asked, "note": body.note, "caseId": str(case.id), "caseNo": case.caseNo,
                     "byRole": user.role, "by": str(user.id), "at": utcnow().isoformat(), "status": "open"}
    await offer.save()
    buyer = await Buyer.get(offer.buyerId)
    if buyer and buyer.userId:
        await Notification(userId=buyer.userId, type="offer.counter", channel="in_app",
                           title=f"Counter-offer for {case.crop} ({case.caseNo})",
                           body=", ".join(f"{g} ₹{v}/kg" for g, v in asked.items() if v is not None) + (f" · {body.note}" if body.note else ""),
                           data={"offerId": str(offer.id), "caseId": str(case.id)}).insert()
    await audit(user.id, "offer.countered", "buyer_offers", offer.id, {"counter": before}, {"counter": offer.counter},
                client_ip(request))
    return OfferOut.of(offer)


class ReplyIn(BaseModel):
    accept: bool


@router.post("/offers/{offer_id}/counter/reply", response_model=OfferOut)
async def reply(offer_id: PydanticObjectId, body: ReplyIn, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    offer = await BuyerOffer.find_one(BuyerOffer.id == offer_id, BuyerOffer.buyerId == buyer.id)
    if offer is None or not offer.counter or offer.counter.get("status") != "open":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No open counter-offer")
    before = offer.model_dump(mode="json")
    if body.accept:
        merged = {**offer.pricesPerKg.model_dump(), **{g: v for g, v in offer.counter["pricesPerKg"].items() if v is not None}}
        offer.pricesPerKg = GradePrices(**merged)
    offer.counter = {**offer.counter, "status": "accepted" if body.accept else "declined", "repliedAt": utcnow().isoformat()}
    await offer.save()
    await audit(user.id, "offer.counter_accepted" if body.accept else "offer.counter_declined", "buyer_offers", offer.id,
                before, offer, client_ip(request))
    by = await User.get(PydanticObjectId(offer.counter["by"])) if offer.counter.get("by") else None
    if by:
        await Notification(userId=by.id, type="offer.counter_reply", channel="in_app",
                           title=f"{buyer.businessName} {'accepted' if body.accept else 'declined'} your price",
                           body=f"Lot {offer.counter.get('caseNo')}" + (": DARE is updating the plan." if body.accept else "."),
                           data={"offerId": str(offer.id), "caseId": offer.counter.get("caseId")}).insert()
    if body.accept:
        from .buyer import _replan_for_offer
        await _replan_for_offer(offer, buyer)
    return OfferOut.of(offer)
