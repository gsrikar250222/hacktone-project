"""Transporter portal: register → FPO verifies → quote → FPO books with the quote → accept → trip updates."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, Fpo, GeoPoint, Shipment, TransportQuote, User

from .conftest import needs_mongo
from .helpers import DEMO_FPO_LOC, Api, staff_login

pytestmark = needs_mongo
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture
def api():
    return Api()


async def _buyer(api, c, buyer_id, phone):
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role = "buyer"
    await u.save()
    b = await Buyer.get(buyer_id)
    b.userId = u.id
    await b.save()


async def _register(api, c, phone, fpo_id, vehicles=None):
    await api.login(c, phone)
    return await c.post("/api/v1/me/onboarding/transporter", json={
        "name": "Ravi Transport", "fpoId": fpo_id, "baseLocation": DEMO_FPO_LOC, "ratePerKm": 22,
        "vehicles": vehicles or [{"vehicleNo": "AP03TX4321", "vehicleType": "Tata Ace", "capacityKg": 1500}]})


async def test_transporter_portal_end_to_end(db, api):
    async with api.client() as farmer, api.client() as admin, api.client() as staff, api.client() as buyer, \
            api.client() as tr, api.client() as other:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        r = await _register(api, tr, "+919877700001", fpo["id"])
        assert r.status_code == 200 and r.json()["status"] == "pending"
        me = (await tr.get("/api/v1/me")).json()
        assert me["user"]["role"] == "transporter" and me["onboardingComplete"]
        # pending: no requests, no quotes
        assert (await tr.get("/api/v1/transporter/requests")).status_code == 403
        # the FPO admin verifies
        await staff_login(api, admin, "+919877700002", PydanticObjectId(fpo["id"]), role="fpo_admin")
        await staff_login(api, staff, "+919877700003", PydanticObjectId(fpo["id"]), role="fpo_staff")
        tid = r.json()["id"]
        reg = (await staff.get("/api/v1/fpo/transporters/registered")).json()
        assert any(x["id"] == tid and x["status"] == "pending" for x in reg)
        assert (await staff.post(f"/api/v1/fpo/transporters/{tid}/verify", json={"action": "verify"})).status_code == 403
        assert (await admin.post(f"/api/v1/fpo/transporters/{tid}/verify", json={"action": "verify"})).json()["status"] == "verified"

        # a confirmed load appears as a request with no phone numbers or farmer names
        await api.farmer(farmer, "+919877700004", fpo["id"])
        case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "unsold",
                                                         "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})).json()
        await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
        load = max((await staff.get(f"/api/v1/fpo/shipments?caseId={case['id']}")).json(), key=lambda x: x["kg"])
        assert (await tr.get("/api/v1/transporter/requests")).json() == []  # not confirmed by the buyer yet
        await _buyer(api, buyer, PydanticObjectId(load["buyerId"]), "+919877700005")
        await buyer.post(f"/api/v1/loads/{load['id']}/confirm")
        reqs = (await tr.get("/api/v1/transporter/requests")).json()
        req = next(x for x in reqs if x["shipmentId"] == load["id"])
        assert req["pickupVillage"] == "Madanapalle" and req["kg"] == load["kg"]
        assert "+91" not in str(reqs) and "Test Farmer" not in str(reqs)

        # quote: vehicle must be mine and big enough
        bad = await tr.post("/api/v1/transporter/quotes", json={"shipmentId": load["id"], "vehicleNo": "KA01AB1111",
                                                                "tripCostPaise": 90000, "hoursToDrop": 3})
        assert bad.status_code == 422
        q = await tr.post("/api/v1/transporter/quotes", json={"shipmentId": load["id"], "vehicleNo": "AP03TX4321",
                                                              "tripCostPaise": 90000, "hoursToDrop": 3})
        assert q.status_code == 201, q.text
        qid = q.json()["id"]
        fq = (await staff.get("/api/v1/fpo/transport-quotes")).json()
        assert any(x.get("id") == qid for x in (fq if isinstance(fq, list) else fq.get("items", [])))

        # FPO books with the transporter's quote → the trip is theirs to accept
        trip_cost = min(90000, load["plannedTransportPaise"])
        b = await staff.post(f"/api/v1/fpo/shipments/{load['id']}/book",
                             json={"vehicleNo": "AP03TX4321", "driverPhone": "+919877700001", "quoteId": qid,
                                   "tripCostPaise": trip_cost})
        assert b.status_code == 200, b.text
        trips = (await tr.get("/api/v1/transporter/trips")).json()
        assert len(trips) == 1 and trips[0]["nextStep"] == "accept" and trips[0]["buyerName"] is None
        assert (await tr.post(f"/api/v1/transporter/trips/{load['id']}/events", json={"kind": "at_pickup"})).status_code == 409
        t = (await tr.post(f"/api/v1/transporter/trips/{load['id']}/accept")).json()
        assert t["accepted"] and t["buyerName"] and t["nextStep"] == "at_pickup"
        photo = (await tr.post("/api/v1/transporter/photos", files={"file": ("p.jpg", JPEG, "image/jpeg")})).json()
        t = (await tr.post(f"/api/v1/transporter/trips/{load['id']}/events",
                           json={"kind": "at_pickup", "photos": [photo["key"]]})).json()
        assert t["nextStep"] == "departed" and len(t["events"][0]["photos"]) == 1
        # cannot leave before FPO weighing; cannot skip steps; others' photo keys refused
        assert (await tr.post(f"/api/v1/transporter/trips/{load['id']}/events", json={"kind": "departed"})).status_code == 409
        assert (await tr.post(f"/api/v1/transporter/trips/{load['id']}/events", json={"kind": "at_drop"})).status_code == 409
        await staff.post(f"/api/v1/shipments/{load['id']}/status", json={"status": "picked_up", "weighedKg": load["plannedKg"]})
        bad = await tr.post(f"/api/v1/transporter/trips/{load['id']}/events",
                            json={"kind": "departed", "photos": ["trips/someoneelse/photo/x.jpg"]})
        assert bad.status_code == 422
        for k in ("departed", "at_drop", "handed_over"):
            t = (await tr.post(f"/api/v1/transporter/trips/{load['id']}/events", json={"kind": k})).json()
        assert t["nextStep"] is None and [e["kind"] for e in t["events"]] == ["at_pickup", "departed", "at_drop", "handed_over"]
        # retrying a recorded update is harmless
        assert (await tr.post(f"/api/v1/transporter/trips/{load['id']}/events", json={"kind": "departed"})).status_code == 200
        # the delivery and acknowledgement still go through the buyer and farmer, and the ledger owes the truck
        await buyer.post(f"/api/v1/shipments/{load['id']}/deliver", json={"receivedKg": load["kg"]})
        await farmer.post(f"/api/v1/shipments/{load['id']}/acknowledge")
        earn = (await tr.get("/api/v1/transporter/earnings")).json()
        assert earn["owedPaise"] == trip_cost and earn["outstandingPaise"] == trip_cost
        score = (await tr.get("/api/v1/transporter/score")).json()
        assert score["band"] == "new" and score["accepted"] == 1 and score["completed"] == 1

        # roles: a farmer cannot use the transporter portal; another FPO cannot verify this transporter
        assert (await farmer.get("/api/v1/transporter/trips")).status_code == 403
        other_fpo = await Fpo(name="Other FPO (tr)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
        await staff_login(api, other, "+919877700006", other_fpo.id, role="fpo_admin")
        assert (await other.post(f"/api/v1/fpo/transporters/{tid}/verify", json={"action": "suspend"})).status_code == 404


async def test_reject_before_pickup_undoes_booking_and_alerts_fpo(db, api):
    async with api.client() as farmer, api.client() as admin, api.client() as buyer, api.client() as tr:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        tid = (await _register(api, tr, "+919877700011", fpo["id"])).json()["id"]
        await staff_login(api, admin, "+919877700012", PydanticObjectId(fpo["id"]), role="fpo_admin")
        await admin.post(f"/api/v1/fpo/transporters/{tid}/verify", json={"action": "verify"})
        await api.farmer(farmer, "+919877700013", fpo["id"])
        case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 600, "reason": "unsold",
                                                         "hoursLeft": 36, "grade": {"A": 60, "B": 40, "C": 0}})).json()
        await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
        load = max((await admin.get(f"/api/v1/fpo/shipments?caseId={case['id']}")).json(), key=lambda x: x["kg"])
        await _buyer(api, buyer, PydanticObjectId(load["buyerId"]), "+919877700014")
        await buyer.post(f"/api/v1/loads/{load['id']}/confirm")
        qid = (await tr.post("/api/v1/transporter/quotes", json={"shipmentId": load["id"], "vehicleNo": "AP03TX4321",
                                                                 "tripCostPaise": 50000, "hoursToDrop": 2})).json()["id"]
        await admin.post(f"/api/v1/fpo/shipments/{load['id']}/book",
                         json={"vehicleNo": "AP03TX4321", "driverPhone": "+919877700011", "quoteId": qid,
                               "tripCostPaise": min(50000, load["plannedTransportPaise"])})
        r = await tr.post(f"/api/v1/transporter/trips/{load['id']}/reject", json={"reason": "truck broke down"})
        assert r.status_code == 200
        s = await Shipment.get(PydanticObjectId(load["id"]))
        assert s.bookedAt is None and s.transporterId is None and s.vehicleNo is None
        row = next(x for x in (await admin.get("/api/v1/fpo/shipments")).json() if x["id"] == load["id"])
        assert row["stage"] == "book_truck"
        c = (await admin.get(f"/api/v1/cases/{case['id']}")).json()["case"]
        assert "truck broke down" in c["needsFpoAttention"]
        # suspension withdraws open quotes
        await tr.post("/api/v1/transporter/quotes", json={"shipmentId": load["id"], "vehicleNo": "AP03TX4321",
                                                          "tripCostPaise": 50000, "hoursToDrop": 2})
        await admin.post(f"/api/v1/fpo/transporters/{tid}/verify", json={"action": "suspend"})
        assert await TransportQuote.find({"transporterId": PydanticObjectId(tid), "status": "open"}).count() == 0
        assert (await tr.get("/api/v1/transporter/requests")).status_code == 403
