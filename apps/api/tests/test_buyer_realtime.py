"""Buyer flow, realtime re-plan within 5 s, notifications, delivery and payments."""
import time

import pytest
from beanie import PydanticObjectId

from app import realtime
from app.integrations.push import MemoryPush, set_push
from app.models import Buyer, Notification, OrgBuyerLink, User

from .conftest import needs_mongo
from .helpers import Api, dispatch, staff_login

pytestmark = needs_mongo


@pytest.fixture
def api():
    set_push(MemoryPush())
    return Api()


@pytest.fixture
def events():
    seen = []
    fn = lambda rooms, event, data: seen.append((time.monotonic(), rooms, event, data))  # noqa: E731
    realtime._listeners.append(fn)
    yield seen
    realtime._listeners.remove(fn)


async def _farmer_case(api, c):
    fpo = (await c.get("/api/v1/fpos")).json()[0]
    await api.farmer(c, "+919811100001", fpo["id"])
    case = (await c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled",
                                                "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})).json()
    await c.post(f"/api/v1/cases/{case['id']}/plan")
    acc = (await c.post(f"/api/v1/cases/{case['id']}/plans/1/accept")).json()
    return case, acc


async def _login_as_buyer(api, c, name: str, phone: str):
    """Attach a login to a seeded demo buyer (the seed has no buyer users)."""
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    b = await Buyer.find_one(Buyer.businessName == name)
    u.role = "buyer"
    await u.save()
    b.userId = u.id
    await b.save()
    return b


async def test_cancel_replans_and_reaches_farmer_within_5s(db, api, events):
    async with api.client() as farmer, api.client() as namma:
        case, acc = await _farmer_case(api, farmer)
        b = await _login_as_buyer(api, namma, "Namma HoReCa Supply", "+919811100002")
        loads = (await namma.get("/api/v1/loads")).json()
        assert len(loads) == 1 and loads[0]["kg"] == 300 and loads[0]["caseNo"] == case["caseNo"]
        assert (await namma.post(f"/api/v1/loads/{loads[0]['id']}/confirm")).json()["buyerConfirmed"] is True

        farmer_user = (await farmer.get("/api/v1/me")).json()["user"]["id"]
        t0 = time.monotonic()
        r = await namma.post(f"/api/v1/loads/{loads[0]['id']}/cancel", json={"reason": "Kitchen closed"})
        assert r.status_code == 200, r.text
        assert (r.json()["newPlanVersion"], r.json()["newPlanNet"]) == (2, 7440)
        plan_events = [e for e in events if e[2] == "plan.updated" and e[3]["version"] == 2 and f"user:{farmer_user}" in e[1]]
        assert plan_events and plan_events[0][0] - t0 < 5.0
        assert plan_events[0][3]["previous"]["net"] == 7836
        assert any(e[2] == "buyer.cancelled" for e in events)

        detail = (await farmer.get(f"/api/v1/cases/{case['id']}")).json()
        assert [p["version"] for p in detail["plans"]] == [2, 1]  # old version kept
        assert detail["plans"][1]["status"] == "accepted" and detail["plans"][0]["status"] == "proposed"
        notes = (await farmer.get("/api/v1/notifications")).json()
        assert notes[0]["type"] == "plan.buyer_cancelled"
        # A retried cancel is idempotent: same answer, no second capacity release, no new plan version
        again = await namma.post(f"/api/v1/loads/{loads[0]['id']}/cancel", json={"reason": "again"})
        assert again.status_code == 200 and again.json()["newPlanVersion"] == 2
        # Namma cannot deliver the cancelled load; farmer accepts v2
        assert (await namma.post(f"/api/v1/shipments/{loads[0]['id']}/deliver", json={"receivedKg": 1})).status_code == 409
        v2 = (await farmer.post(f"/api/v1/cases/{case['id']}/plans/2/accept")).json()
        assert sum(s["kg"] for s in v2["shipments"]) == 1000
        assert b.id is not None


async def test_delivery_partial_rejection_and_payment(db, api, events):
    async with api.client() as farmer, api.client() as fm, api.client() as staff:
        case, _ = await _farmer_case(api, farmer)
        await _login_as_buyer(api, fm, "FreshMart Retail", "+919811100003")
        await staff_login(api, staff, "+919811100013", PydanticObjectId(case["fpoId"]))
        load = (await fm.get("/api/v1/loads")).json()[0]
        assert load["kg"] == 500  # CP-SAT: all 500 kg of grade A to FreshMart (greedy gave it 200)
        # Delivery before pickup is refused: the kg must be weighed by FPO staff first
        r = await fm.post(f"/api/v1/shipments/{load['id']}/deliver", json={"receivedKg": 150})
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_deliverable"
        await dispatch(fm, staff, load["id"])
        r = await fm.post(f"/api/v1/shipments/{load['id']}/deliver", json={"receivedKg": 150, "gradeOk": False, "note": "50 kg bruised"})
        # Buyer's short receipt is not final: it opens a dispute for the FPO to decide
        assert r.json()["status"] == "disputed" and r.json()["deliveryProof"]["receivedKg"] == 150
        assert (await fm.get("/api/v1/payments")).json() == []
        disputes = (await staff.get("/api/v1/fpo/disputes")).json()
        assert len(disputes) == 1 and disputes[0]["reason"] == "grade"
        r = await staff.post(f"/api/v1/fpo/disputes/{disputes[0]['id']}/decision",
                             json={"acceptedKg": {"A": 150}, "note": "photos show 350 kg bruised in transit"})
        assert r.status_code == 200, r.text
        pays = (await fm.get("/api/v1/payments")).json()
        assert pays[0]["amount"] == 1800  # 150 kg × ₹12 (pays only for accepted kg)
        claimed = (await fm.post(f"/api/v1/payments/{pays[0]['id']}/paid", json={"method": "upi", "reference": "UPI123456"})).json()
        assert claimed["status"] == "claimed"  # the buyer's word alone is not "paid"
        assert await Notification.find(Notification.type == "payment.claimed").count() == 1
        detail = (await farmer.get(f"/api/v1/cases/{case['id']}")).json()
        assert detail["payments"][0]["status"] == "claimed" and detail["payments"][0]["amountPaise"] == 180000
        r = await farmer.post(f"/api/v1/payments/{pays[0]['id']}/confirm-received")
        assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["receivedPaise"] == 180000


async def test_offers_surplus_and_new_offer_replan(db, api, events):
    async with api.client() as farmer, api.client() as buyer_c:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        await api.farmer(farmer, "+919811100004", fpo["id"])
        case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 3000, "reason": "price_crash",
                                                         "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})).json()
        v1 = (await farmer.post(f"/api/v1/cases/{case['id']}/plan")).json()
        # New buyer signs up: unverified until the FPO verifies
        await api.login(buyer_c, "+919811100005")
        await buyer_c.post("/api/v1/me/onboarding/buyer", json={
            "name": "Anil", "businessName": "Tirupati Fresh Hotels", "type": "hotel", "location": {"lat": 13.63, "lng": 79.42},
            "city": "Tirupati", "acceptedCrops": ["Tomato"], "acceptedGrades": ["A", "B"]})
        lots = (await buyer_c.get("/api/v1/surplus?radiusKm=300")).json()
        lot = next(x for x in lots if x["caseId"] == case["id"])
        assert lot["distanceKm"] > 50 and "farmerName" not in lot and lot["village"] == "Madanapalle"
        r = await buyer_c.post(f"/api/v1/surplus/{case['id']}/offer", json={"pricesPerKg": {"A": 14}, "capacityKg": 800})
        assert r.status_code == 403  # must be verified first
        b = await Buyer.find_one(Buyer.businessName == "Tirupati Fresh Hotels")
        b.verified = True  # a platform-wide flag alone is not enough: the lot's FPO must verify the buyer
        await b.save()
        r = await buyer_c.post(f"/api/v1/surplus/{case['id']}/offer", json={"pricesPerKg": {"A": 14}, "capacityKg": 800})
        assert r.status_code == 403
        await OrgBuyerLink(fpoId=PydanticObjectId(fpo["id"]), buyerId=b.id, status="verified", evidence="test").insert()
        r = await buyer_c.post(f"/api/v1/surplus/{case['id']}/offer", json={"pricesPerKg": {"A": 14}, "capacityKg": 800})
        assert r.status_code == 201 and r.json()["planUpdated"] is True
        detail = (await farmer.get(f"/api/v1/cases/{case['id']}")).json()
        assert detail["plans"][0]["trigger"] == "new_offer" and detail["plans"][0]["net"] > v1["net"]
        assert any(ln["buyerName"] == "Tirupati Fresh Hotels" for ln in detail["plans"][0]["lines"])
        offers = (await buyer_c.get("/api/v1/offers")).json()
        oid = offers[0]["id"]
        assert (await buyer_c.patch(f"/api/v1/offers/{oid}", json={"status": "paused"})).json()["status"] == "paused"
        assert any(e[2] == "offer.created" for e in events)


async def test_buyer_rbac(db, api):
    async with api.client() as farmer, api.client() as other:
        case, acc = await _farmer_case(api, farmer)
        assert (await farmer.get("/api/v1/loads")).status_code == 403
        await _login_as_buyer(api, other, "Palamaner Cold Storage", "+919811100006")
        sid = acc["shipments"][0]["id"]
        assert (await other.post(f"/api/v1/loads/{sid}/cancel", json={"reason": "not mine"})).status_code == 404


async def test_hub_delivers_to_room_members():
    sent = []

    class FakeWs:
        def __init__(self, name):
            self.name = name

        async def send_text(self, m):
            sent.append((self.name, m))

    hub = realtime.Hub()
    a, b = FakeWs("a"), FakeWs("b")
    hub.join(a, ["user:1"])
    hub.join(b, ["user:2", "fpo:9"])
    n = await hub.emit(["user:1", "fpo:9"], "plan.updated", {"version": 2})
    assert n == 2 and {x for x, _ in sent} == {"a", "b"}


async def test_change_stream_relay_between_instances(db):
    """An event published by another API instance reaches sockets connected to this one."""
    import asyncio

    from app.models import RealtimeEvent
    got = asyncio.Event()

    class FakeWs:
        async def send_text(self, m):
            got.set()

    ws = FakeWs()
    realtime.hub.join(ws, ["user:relay-test"])
    task = asyncio.create_task(realtime.relay_forever())
    try:
        await asyncio.sleep(0.5)  # let the change stream open
        await RealtimeEvent(origin="other-instance", rooms=["user:relay-test"], event="plan.updated", data={"v": 2}).insert()
        await asyncio.wait_for(got.wait(), timeout=5)
    finally:
        task.cancel()
        realtime.hub.leave(ws)
