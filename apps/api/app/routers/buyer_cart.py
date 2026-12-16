"""Multi-lot buyer cart: pick several stuck lots, set your own prices and kg per lot, cap the total, and
submit them as lot-specific offers in one step. DARE still decides each lot's plan; checkout buys nothing."""
from __future__ import annotations

from datetime import timedelta

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from pymongo.errors import DuplicateKeyError

from ..config import get_settings
from ..deps import client_ip, current_buyer
from ..engine import distance_km
from ..models import Buyer, BuyerCart, BuyerOffer, CartItem, GradePrices, OrgBuyerLink, RescueCase, RescuePlan, utcnow
from ..services import plans as plan_svc
from ..services.audit import audit
from ..services.cart import CartLine, allocate, max_spend_paise
from ..services.events import on_offer, on_plan
from ..services.tx import TxAbort, run_in_transaction

router = APIRouter(prefix="/api/v1/buyer/cart", tags=["buyer"])
OPEN_CASE = ("searching", "plan_ready", "no_feasible_plan")


class ItemIn(BaseModel):
    pricesPerKg: GradePrices
    maxKg: int = Field(gt=0, le=500_000)

    @model_validator(mode="after")
    def _one_price(self):
        if all(v is None for v in self.pricesPerKg.model_dump().values()):
            raise ValueError("Give a price for at least one grade")
        return self


class CapacityIn(BaseModel):
    totalCapacityKg: int | None = Field(default=None, gt=0, le=2_000_000)


class CheckoutIn(BaseModel):
    validHours: float = Field(default=12, gt=0, le=72)


async def _open_cart(buyer: Buyer) -> BuyerCart:
    cart = await BuyerCart.find_one(BuyerCart.buyerId == buyer.id, BuyerCart.status == "open")
    if cart is None:
        try:
            cart = await BuyerCart(buyerId=buyer.id).insert()
        except DuplicateKeyError:
            cart = await BuyerCart.find_one(BuyerCart.buyerId == buyer.id, BuyerCart.status == "open")
    return cart


async def _lot_problem(case: RescueCase | None, buyer: Buyer) -> str | None:
    """Why this lot cannot take an offer from this buyer now (None = it can)."""
    if case is None:
        return "Lot not found"
    if case.status not in OPEN_CASE:
        return f"Lot is {case.status.replace('_', ' ')}"
    if case.spoilageDeadline and case.spoilageDeadline <= utcnow():
        return "Lot has spoiled"
    if buyer.acceptedCrops and case.crop not in buyer.acceptedCrops:
        return f"{case.crop} is not in your accepted crops"
    if case.fpoId is None or await OrgBuyerLink.find_one(OrgBuyerLink.fpoId == case.fpoId, OrgBuyerLink.buyerId == buyer.id,
                                                        OrgBuyerLink.status == "verified") is None:
        return "Your business is not verified by this lot's FPO"
    return None


async def _view(cart: BuyerCart, buyer: Buyer) -> dict:
    cases = {c.id: c for c in await RescueCase.find({"_id": {"$in": [i.caseId for i in cart.items]}}).to_list()}
    lines, rows = [], []
    for it in cart.items:
        c = cases.get(it.caseId)
        problem = await _lot_problem(c, buyer)
        hours = round((c.spoilageDeadline - utcnow()).total_seconds() / 3600, 1) if c and c.spoilageDeadline else None
        km = distance_km(buyer.location.latlng(), c.location.latlng()) if c else 0
        grade = {g: getattr(c.aiGrade, g) for g in "ABC"} if c and c.aiGrade else None
        lot_kg = int(c.qtyWeighedKg or c.qtyKg) if c else 0
        rows.append({"caseId": str(it.caseId), "caseNo": c.caseNo if c else None, "crop": c.crop if c else None,
                     "lotKg": lot_kg, "grade": grade, "hoursLeft": hours, "distanceKm": km,
                     "pricesPerKg": it.pricesPerKg.model_dump(), "maxKg": it.maxKg, "available": problem is None,
                     "problem": problem})
        if problem is None:
            lines.append(CartLine(str(it.caseId), c.caseNo, min(it.maxKg, lot_kg), hours, km))
    alloc = {a["caseId"]: a for a in allocate(lines, cart.totalCapacityKg)}
    total_kg = spend = 0
    for r in rows:
        a = alloc.get(r["caseId"])
        r["allocatedKg"] = a["allocatedKg"] if a else 0
        r["rank"] = a["rank"] if a else None
        r["allocationNote"] = a["reason"] if a else r["problem"]
        r["maxSpendPaise"] = max_spend_paise(r["pricesPerKg"], r["grade"], r["allocatedKg"])
        total_kg += r["allocatedKg"]
        spend += r["maxSpendPaise"]
    return {"id": str(cart.id), "status": cart.status, "totalCapacityKg": cart.totalCapacityKg, "items": rows,
            "totals": {"allocatedKg": total_kg, "maxSpendPaise": spend, "lots": sum(1 for r in rows if r["allocatedKg"])},
            "method": "Capacity goes to the lots that spoil soonest, then the nearest (optimal for one capacity limit).",
            "note": "Estimate at your own prices and the lots' grade split. Checkout sends offers; nothing is bought "
                    "until DARE plans a lot, the farmer accepts and you confirm the load.",
            "checkedOutAt": cart.checkedOutAt.isoformat() if cart.checkedOutAt else None, "result": cart.result}


@router.get("")
async def get_cart(bu=Depends(current_buyer)):
    _, buyer = bu
    return await _view(await _open_cart(buyer), buyer)


@router.put("/items/{case_id}")
async def put_item(case_id: PydanticObjectId, body: ItemIn, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    case = await RescueCase.get(case_id)
    problem = await _lot_problem(case, buyer)
    if problem:
        raise HTTPException(409 if case else 404, problem)
    lot_kg = int(case.qtyWeighedKg or case.qtyKg)
    if body.maxKg > lot_kg:
        raise HTTPException(422, f"This lot has {lot_kg:,} kg")
    cart = await _open_cart(buyer)
    items = [i for i in cart.items if i.caseId != case_id]
    if len(items) >= 20:
        raise HTTPException(422, "A cart holds at most 20 lots")
    items.append(CartItem(caseId=case_id, pricesPerKg=body.pricesPerKg, maxKg=body.maxKg))
    cart.items = items
    await cart.save()
    await audit(user.id, "cart.item_set", "buyer_carts", cart.id, after={"caseId": str(case_id), **body.model_dump()},
                ip=client_ip(request))
    return await _view(cart, buyer)


@router.delete("/items/{case_id}")
async def remove_item(case_id: PydanticObjectId, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    cart = await _open_cart(buyer)
    if not any(i.caseId == case_id for i in cart.items):
        raise HTTPException(404, "Lot is not in your cart")
    cart.items = [i for i in cart.items if i.caseId != case_id]
    await cart.save()
    await audit(user.id, "cart.item_removed", "buyer_carts", cart.id, after={"caseId": str(case_id)}, ip=client_ip(request))
    return await _view(cart, buyer)


@router.put("/capacity")
async def set_capacity(body: CapacityIn, bu=Depends(current_buyer)):
    _, buyer = bu
    cart = await _open_cart(buyer)
    cart.totalCapacityKg = body.totalCapacityKg
    await cart.save()
    return await _view(cart, buyer)


@router.post("/checkout")
async def checkout(body: CheckoutIn, request: Request, bu=Depends(current_buyer)):
    """One transaction: re-check every lot, allocate capacity, create one lot-specific offer per allocated
    lot, close the cart. Then DARE re-plans each lot and keeps a new plan only if it pays the farmer more."""
    user, buyer = bu
    cart = await _open_cart(buyer)
    view = await _view(cart, buyer)
    if not view["totals"]["allocatedKg"]:
        raise HTTPException(409, "Nothing to send: add lots that are still open, or raise your capacity")
    if buyer.status != "active":
        raise HTTPException(403, "Your account is suspended")
    now = utcnow()
    rows = [r for r in view["items"] if r["allocatedKg"] > 0]

    async def tx(session):
        cur = await BuyerCart.get(cart.id, session=session)
        if cur.status != "open":
            raise TxAbort(HTTPException(409, "This cart was already sent"))
        made = []
        for r in rows:
            o = BuyerOffer(buyerId=buyer.id, crop=r["crop"], pricesPerKg=GradePrices(**r["pricesPerKg"]),
                           capacityKg=r["allocatedKg"], remainingKg=r["allocatedKg"], validFrom=now,
                           validUntil=now + timedelta(hours=body.validHours),
                           targetCaseId=PydanticObjectId(r["caseId"]), cartId=cart.id)
            await o.insert(session=session)
            made.append((r, o))
        result = [{"caseId": r["caseId"], "caseNo": r["caseNo"], "offerId": str(o.id), "allocatedKg": r["allocatedKg"]}
                  for r, o in made]
        result += [{"caseId": r["caseId"], "caseNo": r["caseNo"], "offerId": None, "allocatedKg": 0,
                    "skipped": r["allocationNote"] or r["problem"]} for r in view["items"] if r["allocatedKg"] == 0]
        res = await BuyerCart.get_pymongo_collection().update_one(
            {"_id": cart.id, "status": "open"},
            {"$set": {"status": "checked_out", "checkedOutAt": now, "result": result, "updatedAt": now}}, session=session)
        if res.modified_count == 0:
            raise TxAbort(HTTPException(409, "This cart was already sent"))
        return made, result

    made, result = await run_in_transaction(tx)
    await audit(user.id, "cart.checked_out", "buyer_carts", cart.id, after={"result": result}, ip=client_ip(request))
    for r, o in made:
        await on_offer(o, buyer)
        r_out = next(x for x in result if x.get("offerId") == str(o.id))
        r_out["planUpdated"] = await _replan_lot(PydanticObjectId(r["caseId"]))
    await BuyerCart.get_pymongo_collection().update_one({"_id": cart.id}, {"$set": {"result": result}})
    done = await BuyerCart.get(cart.id)
    return await _view(done, buyer)


async def _replan_lot(case_id: PydanticObjectId) -> bool:
    case = await RescueCase.get(case_id)
    if case is None or case.status not in OPEN_CASE or case.aiGrade is None:
        return False
    current = await RescuePlan.get(case.activePlanId) if case.activePlanId else None
    try:
        cand = await plan_svc.compute_plan(case, "new_offer", get_settings().default_solver)
    except plan_svc.PlanError:
        return False  # triage, membership or a stale mandi price: the FPO plans it when ready
    if cand.feasible and (current is None or not current.feasible or cand.net > current.net):
        plan = await plan_svc.save_plan(case, cand)
        await on_plan(case, plan, current)
        return True
    return False


@router.get("/history")
async def history(bu=Depends(current_buyer)):
    _, buyer = bu
    carts = await BuyerCart.find(BuyerCart.buyerId == buyer.id, BuyerCart.status == "checked_out").sort(
        "-checkedOutAt").limit(20).to_list()
    return [{"id": str(c.id), "checkedOutAt": c.checkedOutAt.isoformat() if c.checkedOutAt else None,
             "result": c.result} for c in carts]
