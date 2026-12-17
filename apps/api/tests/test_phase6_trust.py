"""QR lot tracking, buyer reliability score, digital receipts."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, Fpo, GeoPoint, Payment, Shipment, User, utcnow
from app.routers.trust import lot_token
from app.services.reliability import buyer_reliability

from .conftest import needs_mongo
from .helpers import Api, staff_login

pytestmark = needs_mongo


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


async def _delivered_and_paid(api, farmer, staff, buyer):
    fpo = (await farmer.get("/api/v1/fpos")).json()[0]
    await api.farmer(farmer, "+919866600001", fpo["id"])
    case = (await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled",
                                                     "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})).json()
    await farmer.post(f"/api/v1/cases/{case['id']}/plan")
    await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
    await staff_login(api, staff, "+919866600002", PydanticObjectId(fpo["id"]), role="fpo_staff")
    load = max((await staff.get(f"/api/v1/fpo/shipments?caseId={case['id']}")).json(), key=lambda r: r["kg"])
    await _buyer(api, buyer, PydanticObjectId(load["buyerId"]), "+919866600003")
    assert (await buyer.post(f"/api/v1/loads/{load['id']}/confirm")).status_code == 200
    await staff.post(f"/api/v1/fpo/shipments/{load['id']}/book", json={"vehicleNo": "AP03TX1111", "driverPhone": "+919800000011"})
    await staff.post(f"/api/v1/shipments/{load['id']}/status", json={"status": "picked_up", "weighedKg": load["plannedKg"]})
    await buyer.post(f"/api/v1/shipments/{load['id']}/deliver", json={"receivedKg": load["kg"]})
    assert (await farmer.post(f"/api/v1/shipments/{load['id']}/acknowledge")).status_code == 200
    pay = await Payment.find_one(Payment.shipmentId == PydanticObjectId(load["id"]))
    return case, load, pay


async def test_lot_history_qr_and_public_scan_hide_people_and_prices(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer, api.client() as anon, \
            api.client() as other_buyer:
        case, load, pay = await _delivered_and_paid(api, farmer, staff, buyer)
        h = (await farmer.get(f"/api/v1/lots/{case['id']}/history")).json()
        actions = [e["action"] for e in h["timeline"]]
        assert actions[0] == "case.created" and "shipment.picked_up" in actions and "shipment.acknowledged" in actions
        assert h["qrUrl"].endswith(f"/#/lot/{case['caseNo']}?t={lot_token(case['caseNo'])}")
        assert (await staff.get(f"/api/v1/lots/{case['id']}/history")).status_code == 200
        # a buyer with a load sees the lot; a buyer without one does not
        assert (await buyer.get(f"/api/v1/lots/{case['id']}/history")).status_code == 200
        on_lot = [s.buyerId for s in await Shipment.find({"caseId": PydanticObjectId(case["id"])}).to_list()]
        other = await Buyer.find_one({"_id": {"$nin": on_lot}, "userId": None})
        await _buyer(api, other_buyer, other.id, "+919866600009")
        assert (await other_buyer.get(f"/api/v1/lots/{case['id']}/history")).status_code == 404
        share = await farmer.get(f"/api/v1/lots/{case['id']}/share-link")
        assert share.status_code == 200 and share.json()["url"] == h["qrUrl"]
        assert (await other_buyer.get(f"/api/v1/lots/{case['id']}/share-link")).status_code == 404
        qr = await farmer.get(f"/api/v1/lots/{case['id']}/qr.svg")
        assert qr.status_code == 200 and qr.headers["content-type"].startswith("image/svg+xml") and b"<svg" in qr.content
        # public scan: needs the token; shows milestones only
        assert (await anon.get(f"/api/v1/public/lots/{case['caseNo']}?t=wrongtoken")).status_code == 404
        pub = await anon.get(f"/api/v1/public/lots/{case['caseNo']}?t={lot_token(case['caseNo'])}")
        assert pub.status_code == 200
        body = pub.text
        assert "Weighed and picked up" in body and "Surplus reported" in body
        for secret in ("+91986660", "Test Farmer", "net", "price", "buyerId", "AP03TX", "location", "village"):
            assert secret not in body
        assert set(pub.json()) == {"caseNo", "crop", "qtyKg", "qtyWeighedKg", "grade", "status", "reportedAt",
                                   "fpoName", "milestones"}


async def test_receipt_only_after_confirmed_and_only_for_parties(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer, api.client() as other:
        case, load, pay = await _delivered_and_paid(api, farmer, staff, buyer)
        assert (await farmer.get(f"/api/v1/payments/{pay.id}/receipt")).status_code == 409
        assert (await buyer.post(f"/api/v1/payments/{pay.id}/paid", json={"method": "upi", "reference": "UPI-778899"})).status_code == 200
        assert (await farmer.post(f"/api/v1/payments/{pay.id}/confirm-received")).status_code == 200
        for c in (farmer, buyer, staff):
            r = await c.get(f"/api/v1/payments/{pay.id}/receipt")
            assert r.status_code == 200, r.text
        rc = r.json()
        assert rc["receiptNo"].startswith(f"RCPT-{case['caseNo']}-") and rc["amountPaise"] == rc["receivedPaise"] > 0
        assert rc["reference"] == "UPI-778899" and rc["farmerName"] == "Test Farmer" and "does not hold" in rc["note"]
        other_fpo = await Fpo(name="Other FPO (rcpt)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
        await staff_login(api, other, "+919866600008", other_fpo.id, role="fpo_staff")
        assert (await other.get(f"/api/v1/payments/{pay.id}/receipt")).status_code == 404


async def test_reliability_is_new_until_three_loads_then_scores_from_the_record(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer:
        case, load, pay = await _delivered_and_paid(api, farmer, staff, buyer)
        bid = PydanticObjectId(load["buyerId"])
        r = (await buyer.get("/api/v1/buyer/reliability")).json()
        assert r["band"] == "new" and r["score"] is None and r["loadsDelivered"] == 1
        assert (await staff.get(f"/api/v1/fpo/buyers/{bid}/reliability")).json()["loadsAssigned"] == r["loadsAssigned"]
        assert (await farmer.get(f"/api/v1/fpo/buyers/{bid}/reliability")).status_code == 403
    # add history: one cancelled and one lapsed load, plus the delivered one → 1 of 3 kept
    base = await Shipment.find_one(Shipment.id == PydanticObjectId(load["id"]))
    for st in ("cancelled", "lapsed"):
        await Shipment(planId=base.planId, caseId=base.caseId, buyerId=bid, kg=100, status=st).insert()
    rel = await buyer_reliability(bid)
    n = rel.loadsAssigned
    kept = n - 2
    assert rel.loadsCancelled == 1 and rel.loadsLapsed == 1 and rel.score is not None
    expected = round(100 * (0.40 * kept / n + 0.35 * 1.0 + 0.25 * 1.0))  # nothing due yet, no disputes
    assert rel.score == expected and rel.band in ("fair", "weak", "strong")
    assert any("loads kept" in e for e in rel.explain)


async def test_overdue_unpaid_counts_as_late(db):
    from app.models import Buyer as B
    b = await B.find_one({})
    for _ in range(3):
        await Shipment(planId=PydanticObjectId(), caseId=PydanticObjectId(), buyerId=b.id, kg=10,
                       status="delivered").insert()
    await Payment(shipmentId=PydanticObjectId(), farmerId=PydanticObjectId(), buyerId=b.id, amount=1.0, amountPaise=100,
                  dueAt=utcnow().replace(year=2020)).insert()
    rel = await buyer_reliability(b.id)
    assert rel.paymentsDue >= 1 and rel.paymentsLate >= 1
