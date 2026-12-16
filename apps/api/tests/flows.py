"""End-to-end flows through the real endpoints, shared by the feature tests.

`settled_sale` walks: farmer reports → plan → accept → each buyer confirms → FPO books and weighs →
buyer receives → farmer acknowledges (settlement journal) → optionally buyer claims paid and farmer confirms.
All buyers and the FPO are the seeded demo records (isDemo)."""
from __future__ import annotations

import itertools

from beanie import PydanticObjectId

from app.models import Buyer, Payment, Shipment, User

from .helpers import dispatch, staff_login

LOT = {"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled", "hoursLeft": 36,
       "grade": {"A": 50, "B": 30, "C": 20}}
_phones = itertools.count(1)


def phone(prefix: str = "+91970") -> str:
    return f"{prefix}{next(_phones):07d}"


async def as_buyer(api, c, buyer_id) -> Buyer:
    p = phone("+91971")
    await api.login(c, p)
    u = await User.find_one(User.phone == p)
    u.role = "buyer"
    await u.save()
    b = await Buyer.get(buyer_id)
    b.userId = u.id
    await b.save()
    return b


async def new_case(api, farmer, *, fpo_id: str | None = None, onboard: bool = True, **over) -> dict:
    if onboard:
        fpo_id = fpo_id or (await farmer.get("/api/v1/fpos")).json()[0]["id"]
        await api.farmer(farmer, phone(), fpo_id)
    r = await farmer.post("/api/v1/cases", json={**LOT, **over})
    assert r.status_code == 201, r.text
    return r.json()


async def settled_sale(api, farmer, staff, *, onboard: bool = True, receive_fraction: float = 1.0,
                       confirm_payment: bool = True, **over) -> dict:
    """Returns {case, shipments, payments}. `staff` gets logged in as the demo FPO's admin if needed."""
    case = await new_case(api, farmer, onboard=onboard, **over)
    assert (await farmer.post(f"/api/v1/cases/{case['id']}/plan")).status_code == 201
    r = await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
    assert r.status_code == 200, r.text
    if "Authorization" not in staff.headers:
        fpo_id = (await farmer.get("/api/v1/fpos")).json()[0]["id"]
        await staff_login(api, staff, phone("+91972"), PydanticObjectId(fpo_id), role="fpo_admin")
    ships = await Shipment.find({"caseId": PydanticObjectId(case["id"]), "status": "assigned"}).to_list()
    pays = []
    for s in ships:
        async with api.client() as buyer:
            await as_buyer(api, buyer, s.buyerId)
            await dispatch(buyer, staff, str(s.id))
            got = int(round(s.kg * receive_fraction))
            r = await buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": got, "gradeOk": True})
            assert r.status_code == 200, r.text
            r = await farmer.post(f"/api/v1/shipments/{s.id}/acknowledge")
            assert r.status_code == 200, r.text
            pay = await Payment.find_one(Payment.shipmentId == s.id)
            if pay and confirm_payment:
                r = await buyer.post(f"/api/v1/payments/{pay.id}/paid", json={"method": "upi", "reference": f"UPI{s.id}"})
                assert r.status_code == 200, r.text
                r = await farmer.post(f"/api/v1/payments/{pay.id}/confirm-received")
                assert r.status_code == 200, r.text
            if pay:
                pays.append(await Payment.get(pay.id))
    return {"case": case, "shipments": [await Shipment.get(s.id) for s in ships], "payments": pays}
