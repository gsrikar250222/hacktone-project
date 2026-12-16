"""Counter-offers: the farmer or FPO asks one buyer on the plan for a higher price; the buyer accepts or declines."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, BuyerOffer, Notification, RescueCase, RescuePlan, User

from .conftest import needs_mongo
from .helpers import Api, staff_login

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


async def _lot_with_plan(api, farmer):
    fpo = (await farmer.get("/api/v1/fpos")).json()[0]
    await api.farmer(farmer, "+919855500001", fpo["id"])
    case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled",
                                                     "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})).json()
    assert (await farmer.post(f"/api/v1/cases/{case['id']}/plan")).status_code == 201
    rc = await RescueCase.get(PydanticObjectId(case["id"]))
    plan = await RescuePlan.get(rc.activePlanId)
    line = max((ln for ln in plan.lines if ln.offerId), key=lambda ln: ln.kg)
    offer = await BuyerOffer.get(line.offerId)
    return fpo, case, offer


async def _as_buyer(api, c, buyer_id, phone):
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role = "buyer"
    await u.save()
    b = await Buyer.get(buyer_id)
    b.userId = u.id
    await b.save()
    return u


async def test_farmer_counter_then_buyer_accepts_and_prices_merge(db, api):
    async with api.client() as farmer, api.client() as buyer:
        _, case, offer = await _lot_with_plan(api, farmer)
        bu = await _as_buyer(api, buyer, offer.buyerId, "+919855500003")
        cur = offer.pricesPerKg.model_dump()
        grade = next(g for g, v in cur.items() if v is not None)
        lower = {grade: cur[grade] - 1}
        r = await farmer.post(f"/api/v1/offers/{offer.id}/counter", json={"caseId": case["id"], "pricesPerKg": lower})
        assert r.status_code == 422, r.text  # a counter can only ask for more
        r = await farmer.post(f"/api/v1/offers/{offer.id}/counter", json={"caseId": case["id"], "pricesPerKg": {}})
        assert r.status_code == 422
        ask = {grade: cur[grade] + 2}
        r = await farmer.post(f"/api/v1/offers/{offer.id}/counter",
                              json={"caseId": case["id"], "pricesPerKg": ask, "note": "Fresh, firm fruit"})
        assert r.status_code == 200, r.text
        assert r.json()["counter"]["status"] == "open" and r.json()["counter"]["caseNo"] == case["caseNo"]
        # only one open counter at a time
        r2 = await farmer.post(f"/api/v1/offers/{offer.id}/counter", json={"caseId": case["id"], "pricesPerKg": ask})
        assert r2.status_code == 409

        n = await Notification.find_one(Notification.userId == bu.id, Notification.type == "offer.counter")
        assert n is not None and "Fresh, firm fruit" in n.body
        # the farmer cannot answer their own counter
        assert (await farmer.post(f"/api/v1/offers/{offer.id}/counter/reply", json={"accept": True})).status_code == 403
        r = await buyer.post(f"/api/v1/offers/{offer.id}/counter/reply", json={"accept": True})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["counter"]["status"] == "accepted"
        assert body["pricesPerKg"][grade] == ask[grade]
        for g, v in cur.items():  # grades not asked keep their price
            if g != grade:
                assert body["pricesPerKg"][g] == v
        fu = await User.find_one(User.phone == "+919855500001")
        assert await Notification.find_one(Notification.userId == fu.id, Notification.type == "offer.counter_reply")
        # nothing left to answer
        assert (await buyer.post(f"/api/v1/offers/{offer.id}/counter/reply", json={"accept": True})).status_code == 404


async def test_fpo_staff_counter_and_buyer_declines_keeps_price(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer, api.client() as other:
        fpo, case, offer = await _lot_with_plan(api, farmer)
        cur = offer.pricesPerKg.model_dump()
        grade = next(g for g, v in cur.items() if v is not None)
        await staff_login(api, staff, "+919855500002", PydanticObjectId(fpo["id"]), role="fpo_staff")
        r = await staff.post(f"/api/v1/offers/{offer.id}/counter",
                             json={"caseId": case["id"], "pricesPerKg": {grade: cur[grade] + 1}})
        assert r.status_code == 200, r.text
        # another farmer can't counter on this lot
        await api.farmer(other, "+919855500009", fpo["id"])
        r = await other.post(f"/api/v1/offers/{offer.id}/counter",
                             json={"caseId": case["id"], "pricesPerKg": {grade: cur[grade] + 5}})
        assert r.status_code == 404
        await _as_buyer(api, buyer, offer.buyerId, "+919855500004")
        r = await buyer.post(f"/api/v1/offers/{offer.id}/counter/reply", json={"accept": False})
        assert r.status_code == 200, r.text
        assert r.json()["counter"]["status"] == "declined"
        assert r.json()["pricesPerKg"][grade] == cur[grade]
        # after a decline the farmer may ask again
        r = await farmer.post(f"/api/v1/offers/{offer.id}/counter",
                              json={"caseId": case["id"], "pricesPerKg": {grade: cur[grade] + 0.5}})
        assert r.status_code == 200, r.text


async def test_counter_rejects_offer_not_on_plan_and_buyers(db, api):
    async with api.client() as farmer, api.client() as buyer:
        _, case, offer = await _lot_with_plan(api, farmer)
        rc = await RescueCase.get(PydanticObjectId(case["id"]))
        plan = await RescuePlan.get(rc.activePlanId)
        used = {ln.offerId for ln in plan.lines}
        stray = await BuyerOffer.find_one({"crop": "Tomato", "status": "open", "_id": {"$nin": list(used)}})
        if stray is not None:
            r = await farmer.post(f"/api/v1/offers/{stray.id}/counter",
                                  json={"caseId": case["id"], "pricesPerKg": {"A": 99}})
            assert r.status_code == 409
        await _as_buyer(api, buyer, offer.buyerId, "+919855500005")
        r = await buyer.post(f"/api/v1/offers/{offer.id}/counter", json={"caseId": case["id"], "pricesPerKg": {"A": 99}})
        assert r.status_code == 403
