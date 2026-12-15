"""Phase 4: the full pilot lifecycle and its failure paths, through the real HTTP endpoints.

report → FPO triage → plan → farmer accepts → buyer confirms (app or phone) → truck booked → pickup weighed →
buyer records receipt → farmer acknowledges (two-party handover) → settlement journal → buyer claims paid →
farmer confirms receipt → reconciliation clean. Plus: lapsed confirmations, transport quotes, cost guard,
disputes, dispute window, auto-acknowledge, expiry jobs, failed background jobs, cross-tenant access.
All buyers and FPOs here are the seeded DEMO DATA (isDemo: true), never real businesses.
"""
import asyncio
from datetime import timedelta

import pytest
from beanie import PydanticObjectId

from app.models import (
    AuditLog,
    Buyer,
    BuyerOffer,
    Fpo,
    GeoPoint,
    LedgerJournal,
    Notification,
    OutboxEvent,
    Payment,
    RescueCase,
    RescuePlan,
    Shipment,
    TransportQuote,
    User,
    utcnow,
)
from app.services import outbox, workflow
from app.services import plans as svc

from .conftest import needs_mongo
from .helpers import Api, dispatch, staff_login

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


def code(r) -> str | None:
    try:
        return r.json()["error"]["code"]
    except (KeyError, TypeError, ValueError):
        return None


async def _buyer_client(api, c, buyer_id, phone: str) -> Buyer:
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role = "buyer"
    await u.save()
    b = await Buyer.get(buyer_id)
    b.userId = u.id
    await b.save()
    return b


async def _new_case(api, farmer, phone: str, qty: int = 1000, hours: float = 36) -> dict:
    fpo = (await farmer.get("/api/v1/fpos")).json()[0]
    await api.farmer(farmer, phone, fpo["id"])
    r = await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": qty, "reason": "buyer_cancelled",
                                                 "hoursLeft": hours, "grade": {"A": 50, "B": 30, "C": 20}})
    assert r.status_code == 201, r.text
    return r.json()


async def _accepted(api, farmer, phone: str) -> tuple[dict, list[Shipment]]:
    case = await _new_case(api, farmer, phone)
    assert (await farmer.post(f"/api/v1/cases/{case['id']}/plan")).status_code == 201
    r = await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
    assert r.status_code == 200, r.text
    ships = await Shipment.find({"caseId": PydanticObjectId(case["id"]), "status": "assigned"}).to_list()
    assert ships
    return case, ships


async def _admin_of(fpo_id) -> User:
    return await User(phone="+919844409999", name="FPO Admin (test)", role="fpo_admin", fpoId=fpo_id).insert()


# ── The whole lifecycle ───────────────────────────────────────────────────
async def test_end_to_end_dry_run_report_to_reconciled_payment(db, api):
    fpo = await Fpo.find_one({"isDemo": True})
    fpo.settings.requireTriage = True  # staff-assisted pilot mode
    await fpo.save()
    async with api.client() as farmer, api.client() as staff:
        case = await _new_case(api, farmer, "+919844400001")
        await staff_login(api, staff, "+919844400002", fpo.id)
        # 1. Membership and triage gates
        r = await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        assert r.status_code == 409 and code(r) == "membership_pending"
        assert (await staff.post(f"/api/v1/fpo/farmers/{case['farmerId']}/membership", json={"action": "approve"})).status_code == 200
        r = await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        assert r.status_code == 409 and code(r) == "triage_pending"
        r = await staff.post(f"/api/v1/fpo/cases/{case['id']}/triage",
                             json={"weighedKg": 980, "grade": {"A": 50, "B": 30, "C": 20}, "note": "weighed at the farm gate"})
        assert r.status_code == 200, r.text
        # 2. Plan (CP-SAT, independently validated) and farmer acceptance
        r = await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        assert r.status_code == 201, r.text
        plan = await RescuePlan.find_one({"caseId": PydanticObjectId(case["id"])})
        assert plan.solver == "cpsat" and plan.validation["ok"] is True
        assert (await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")).status_code == 200
        ships = await Shipment.find({"caseId": PydanticObjectId(case["id"]), "status": "assigned"}).to_list()
        assert ships and all(s.confirmBy is not None and not s.buyerConfirmed for s in ships)
        # 3. Each buyer confirms (the first by phone through the FPO, the rest in the app), truck booked, weighed
        buyers = {}
        for i, s in enumerate(ships):
            c = api.client()
            await _buyer_client(api, c, s.buyerId, f"+91984440010{i}")
            buyers[str(s.id)] = c
            if i == 0:
                r = await staff.post(f"/api/v1/fpo/shipments/{s.id}/confirm-buyer",
                                     json={"note": "Owner confirmed on +91 98xxxx at 10:05"})
                assert r.status_code == 200 and (await Shipment.get(s.id)).buyerConfirmedVia == "fpo_phone"
                await staff.post(f"/api/v1/fpo/shipments/{s.id}/book", json={"vehicleNo": "AP03TX0001",
                                                                             "driverPhone": "+919800000002"})
                planned = workflow.planned_kg(s)
                r = await staff.post(f"/api/v1/shipments/{s.id}/status", json={"status": "picked_up", "weighedKg": planned})
                assert r.status_code == 200, r.text
            else:
                await dispatch(c, staff, str(s.id))
        assert (await RescueCase.get(PydanticObjectId(case["id"]))).status == "in_transit"
        # 4. Buyer records full receipt; farmer acknowledges → settled; buyer claims; farmer confirms
        for s in ships:
            c = buyers[str(s.id)]
            r = await c.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": s.kg, "gradeOk": True})
            assert r.status_code == 200 and r.json()["status"] == "delivered", r.text
            assert (await Payment.find_one(Payment.shipmentId == s.id)) is None  # nothing owed until both agree
            r = await farmer.post(f"/api/v1/shipments/{s.id}/acknowledge")
            assert r.status_code == 200, r.text
            pay = await Payment.find_one(Payment.shipmentId == s.id)
            assert pay.status == "pending" and pay.amountPaise > 0
            r = await c.post(f"/api/v1/payments/{pay.id}/paid", json={"method": "upi", "reference": f"UPI-E2E-{s.id}"})
            assert r.json()["status"] == "claimed"
            r = await farmer.post(f"/api/v1/payments/{pay.id}/confirm-received")
            assert r.status_code == 200 and r.json()["status"] == "paid", r.text
            await c.aclose()
        assert (await RescueCase.get(PydanticObjectId(case["id"]))).status == "rescued"
        rec = (await staff.get("/api/v1/fpo/ledger/reconciliation")).json()
        assert rec["ok"] is True, rec
        kinds = {j.kind for j in await LedgerJournal.find({"caseId": PydanticObjectId(case["id"])}).to_list()}
        assert kinds == {"sale_settlement", "payment_received"}


# ── Buyer confirmation lapses ─────────────────────────────────────────────
async def test_unconfirmed_allocation_lapses_releases_capacity_and_replans_residual(db, api):
    async with api.client() as farmer, api.client() as late:
        case, ships = await _accepted(api, farmer, "+919844400201")
        s = ships[0]
        before = (await BuyerOffer.get(s.offerId)).remainingKg
        await Shipment.get_pymongo_collection().update_many({"caseId": s.caseId}, {"$set": {"confirmBy": utcnow() - timedelta(minutes=1)}})
        await _buyer_client(api, late, s.buyerId, "+919844400202")
        r = await late.post(f"/api/v1/loads/{s.id}/confirm")  # too late
        assert r.status_code == 409 and code(r) == "not_confirmable"
        report = await workflow.run_periodic()
        assert report["lapsed"] == len(ships) and report["outbox"]["done"] >= 1
        assert (await Shipment.get(s.id)).status == "lapsed"
        assert (await BuyerOffer.get(s.offerId)).remainingKg == before + s.kg
        latest = await RescuePlan.find({"caseId": s.caseId}).sort("-version").first_or_none()
        assert latest.version == 2 and latest.trigger == "allocation_lapsed"
        # Running the job again changes nothing (no second release, no second re-plan)
        again = await workflow.run_periodic()
        assert again["lapsed"] == 0 and (await BuyerOffer.get(s.offerId)).remainingKg == before + s.kg
        assert await RescuePlan.find({"caseId": s.caseId}).count() == 2


async def test_automatic_replanning_stops_after_the_configured_rounds_and_asks_a_person(db, api):
    async with api.client() as farmer:
        case, ships = await _accepted(api, farmer, "+919844400301")
    c = await RescueCase.get(PydanticObjectId(case["id"]))
    admin = await _admin_of(c.fpoId)
    settings = await svc.cost_settings_for(c)
    await RescueCase.get_pymongo_collection().update_one({"_id": c.id}, {"$set": {"autoReplanRounds": settings.maxAutoReplanRounds}})
    await Shipment.get_pymongo_collection().update_many({"caseId": c.id}, {"$set": {"confirmBy": utcnow() - timedelta(minutes=1)}})
    await workflow.run_periodic()
    c = await RescueCase.get(c.id)
    assert c.needsFpoAttention and "automatic re-plans" in c.needsFpoAttention
    assert await RescuePlan.find({"caseId": c.id}).count() == 1
    assert await Notification.find({"userId": admin.id, "type": "fpo.alert"}).count() >= 1


# ── Invalid state transitions ─────────────────────────────────────────────
async def test_invalid_transitions_are_refused(db, api):
    async with api.client() as farmer, api.client() as buyer, api.client() as staff:
        case, ships = await _accepted(api, farmer, "+919844400401")
        s = max(ships, key=lambda x: x.kg)
        await _buyer_client(api, buyer, s.buyerId, "+919844400402")
        await staff_login(api, staff, "+919844400403", PydanticObjectId(case["fpoId"]))
        planned = workflow.planned_kg(s)
        book = {"vehicleNo": "AP03TX0002", "driverPhone": "+919800000003"}
        # booking or pickup before the buyer confirms
        r = await staff.post(f"/api/v1/fpo/shipments/{s.id}/book", json=book)
        assert r.status_code == 409 and code(r) == "buyer_not_confirmed"
        r = await staff.post(f"/api/v1/shipments/{s.id}/status", json={"status": "picked_up", "weighedKg": planned})
        assert r.status_code == 409 and code(r) == "buyer_not_confirmed"
        # acknowledge / deliver before anything moved
        assert code(await farmer.post(f"/api/v1/shipments/{s.id}/acknowledge")) == "not_acknowledgeable"
        assert code(await buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": s.kg})) == "not_deliverable"
        # confirm twice is harmless
        assert (await buyer.post(f"/api/v1/loads/{s.id}/confirm")).status_code == 200
        assert (await buyer.post(f"/api/v1/loads/{s.id}/confirm")).status_code == 200
        # pickup without a truck, and over the agreed weight
        r = await staff.post(f"/api/v1/shipments/{s.id}/status", json={"status": "picked_up", "weighedKg": planned})
        assert r.status_code == 409 and code(r) == "not_booked"
        assert (await staff.post(f"/api/v1/fpo/shipments/{s.id}/book", json=book)).status_code == 200
        heavy = {g: kg * 2 for g, kg in planned.items() if kg}
        r = await staff.post(f"/api/v1/shipments/{s.id}/status", json={"status": "picked_up", "weighedKg": heavy})
        assert r.status_code == 422 and code(r) == "over_weight"
        # four concurrent pickups: exactly one wins
        rs = await asyncio.gather(*[staff.post(f"/api/v1/shipments/{s.id}/status",
                                               json={"status": "picked_up", "weighedKg": planned}) for _ in range(4)])
        assert sorted(r.status_code for r in rs) == [200, 409, 409, 409]
        # a picked-up load can no longer be cancelled by the buyer or re-booked
        r = await buyer.post(f"/api/v1/loads/{s.id}/cancel", json={"reason": "changed my mind"})
        assert r.status_code == 409 and code(r) == "not_cancellable"
        assert code(await staff.post(f"/api/v1/fpo/shipments/{s.id}/book", json=book)) == "not_bookable"
        # buyer cannot acknowledge its own receipt; delivery then acknowledge twice settles once
        assert (await buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": s.kg})).status_code == 200
        assert (await buyer.post(f"/api/v1/shipments/{s.id}/acknowledge")).status_code == 403
        assert (await farmer.post(f"/api/v1/shipments/{s.id}/acknowledge")).status_code == 200
        assert (await farmer.post(f"/api/v1/shipments/{s.id}/acknowledge")).status_code == 200
        assert await Payment.find(Payment.shipmentId == s.id).count() == 1
        assert await LedgerJournal.find({"shipmentId": s.id, "kind": "sale_settlement"}).count() == 1
        # disputes after settlement are refused
        r = await farmer.post(f"/api/v1/shipments/{s.id}/disputes", json={"reason": "damaged", "note": "late complaint"})
        assert r.status_code == 409 and code(r) == "not_disputable"


# ── Disputes, the dispute window, auto-acknowledgement ────────────────────
async def test_farmer_dispute_within_window_is_decided_by_fpo_and_settles_only_accepted_kg(db, api):
    async with api.client() as farmer, api.client() as buyer, api.client() as staff, api.client() as other_admin:
        case, ships = await _accepted(api, farmer, "+919844400501")
        s = max(ships, key=lambda x: x.kg)
        await _buyer_client(api, buyer, s.buyerId, "+919844400502")
        await staff_login(api, staff, "+919844400503", PydanticObjectId(case["fpoId"]))
        await dispatch(buyer, staff, str(s.id))
        assert (await buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": s.kg})).status_code == 200
        r = await farmer.post(f"/api/v1/shipments/{s.id}/disputes",
                              json={"reason": "other", "note": "buyer's weighbridge slip shows less than ours"})
        assert r.status_code == 201, r.text
        did = r.json()["id"]
        assert (await Shipment.get(s.id)).status == "disputed"
        assert (await farmer.post(f"/api/v1/shipments/{s.id}/acknowledge")).status_code == 409
        # another FPO's admin cannot see or decide it; FPO staff (not admin) cannot decide
        other = await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
        await staff_login(api, other_admin, "+919844400504", other.id)
        assert (await other_admin.get("/api/v1/fpo/disputes")).json() == []
        decision = {"acceptedKg": {g: kg for g, kg in workflow.planned_kg(s).items()}, "note": "slips match ours"}
        assert (await other_admin.post(f"/api/v1/fpo/disputes/{did}/decision", json=decision)).status_code == 404
        u = await User.find_one(User.phone == "+919844400503")
        u.role = "fpo_staff"
        await u.save()
        assert (await staff.post(f"/api/v1/fpo/disputes/{did}/decision", json=decision)).status_code == 403
        u.role = "fpo_admin"
        await u.save()
        half = {g: kg // 2 for g, kg in workflow.planned_kg(s).items()}
        r = await staff.post(f"/api/v1/fpo/disputes/{did}/decision", json={"acceptedKg": half, "note": "half was spoiled"})
        assert r.status_code == 200 and r.json()["status"] == "decided"
        assert code(await staff.post(f"/api/v1/fpo/disputes/{did}/decision", json=decision)) == "already_decided"
        pay = await Payment.find_one(Payment.shipmentId == s.id)
        expected = sum(int(round(i.price * 100)) * half[i.grade] for i in s.items)
        assert pay.amountPaise == expected


async def test_dispute_window_closes_and_silence_auto_acknowledges(db, api):
    async with api.client() as farmer, api.client() as buyer, api.client() as staff:
        case, ships = await _accepted(api, farmer, "+919844400601")
        s = max(ships, key=lambda x: x.kg)
        await _buyer_client(api, buyer, s.buyerId, "+919844400602")
        await staff_login(api, staff, "+919844400603", PydanticObjectId(case["fpoId"]))
        await dispatch(buyer, staff, str(s.id))
        await buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": s.kg})
        await Shipment.get_pymongo_collection().update_one(
            {"_id": s.id}, {"$set": {"handover.windowEndsAt": utcnow() - timedelta(minutes=1)}})
        r = await farmer.post(f"/api/v1/shipments/{s.id}/disputes", json={"reason": "damaged", "note": "too late now"})
        assert r.status_code == 409 and code(r) == "window_closed"
        report = await workflow.run_periodic()
        assert report["autoAcknowledged"] == 1
        h = (await Shipment.get(s.id)).handover
        assert h["status"] == "auto_acknowledged"
        assert await Payment.find(Payment.shipmentId == s.id).count() == 1
        assert (await workflow.run_periodic())["autoAcknowledged"] == 0


async def test_short_pickup_triggers_a_replan_of_the_shortfall(db, api):
    async with api.client() as farmer, api.client() as buyer, api.client() as staff:
        case, ships = await _accepted(api, farmer, "+919844400701")
        s = max(ships, key=lambda x: x.kg)
        await _buyer_client(api, buyer, s.buyerId, "+919844400702")
        await staff_login(api, staff, "+919844400703", PydanticObjectId(case["fpoId"]))
        planned = workflow.planned_kg(s)
        short = {g: kg // 2 for g, kg in planned.items()}
        await dispatch(buyer, staff, str(s.id), weighed=short)
        ev = await OutboxEvent.find_one({"type": "case.replan", "payload.trigger": "quantity_changed"})
        assert ev is not None
        # delivery is checked against the weighed kg, not the plan
        r = await buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedByGrade": planned})
        assert r.status_code == 422 and code(r) == "bad_weight"


# ── Transport quotes ──────────────────────────────────────────────────────
async def test_quoted_shared_route_is_used_by_the_plan_and_the_cost_guard_stops_a_pricier_truck(db, api):
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    async with api.client() as staff, api.client() as buyer:
        await staff_login(api, staff, "+919844400801", case.fpoId)
        v1 = await svc.compute_plan(case)
        assert v1.transportBasis == "estimate"
        top = sorted({ln.buyerId for ln in v1.lines}, key=str)[:2]
        unlinked = await Buyer(businessName="Unlinked Buyer (test)", type="retail", city="Kolar",
                               location=GeoPoint.of(13.1, 78.1), receiveHours=1, isDemo=True).insert()
        bad = {"transporterName": "Test Transport", "vehicleType": "Tata Ace", "capacityKg": 1500, "tripCostPaise": 150000,
               "stops": [str(unlinked.id)], "hoursToStop": [2], "validHours": 6, "source": "phone"}
        assert (await staff.post("/api/v1/fpo/transport-quotes", json=bad)).status_code == 422
        q = {**bad, "stops": [str(b) for b in top], "hoursToStop": [1.5, 2.5][: len(top)]}
        r = await staff.post("/api/v1/fpo/transport-quotes", json=q)
        assert r.status_code == 201, r.text
        qid = r.json()["id"]
        v2 = await svc.compute_plan(case)
        assert v2.validation["ok"] is True and v2.inputsSnapshot["transportQuotes"]
        quoted = [ln for ln in v2.lines if ln.transportBasis == "quoted"]
        assert quoted, "the quoted truck should be cheaper than the estimate and be used"
        # an expired quote is ignored
        await TransportQuote.get_pymongo_collection().update_one({"_id": PydanticObjectId(qid)},
                                                                 {"$set": {"validUntil": utcnow() - timedelta(minutes=1)}})
        assert (await svc.compute_plan(case)).transportBasis == "estimate"
        assert (await workflow.expire_offers()) == 0
        assert (await TransportQuote.get(PydanticObjectId(qid))).status == "expired"
        # cost guard at booking
        _, ships = await svc.accept_plan(await RescueCase.get(case.id), 1)  # the seeded v1 (estimated transport)
        s = max(ships, key=lambda x: x.kg)
        await _buyer_client(api, buyer, s.buyerId, "+919844400802")
        assert (await buyer.post(f"/api/v1/loads/{s.id}/confirm")).status_code == 200
        planned = workflow.planned_transport_paise(s)
        r = await staff.post(f"/api/v1/fpo/shipments/{s.id}/book",
                             json={"vehicleNo": "AP03TX0003", "driverPhone": "+919800000004", "tripCostPaise": planned * 2 + 10_000})
        assert r.status_code == 409 and code(r) == "transport_cost_changed"
        r = await staff.post(f"/api/v1/fpo/shipments/{s.id}/book",
                             json={"vehicleNo": "AP03TX0003", "driverPhone": "+919800000004", "tripCostPaise": planned})
        assert r.status_code == 200
        r = await staff.post(f"/api/v1/fpo/shipments/{s.id}/book",
                             json={"vehicleNo": "AP03TX0003", "driverPhone": "+919800000004", "quoteId": qid})
        assert r.status_code == 409 and code(r) == "quote_invalid"


async def test_require_quoted_transport_leaves_unquoted_buyers_out(db):
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    fpo = await Fpo.get(case.fpoId)
    fpo.settings.requireQuotedTransport = True
    await fpo.save()
    plan = await svc.compute_plan(case)
    assert plan.lines == [] or all(ln.transportBasis == "quoted" for ln in plan.lines)
    assert plan.validation["ok"] is True


# ── Expiry jobs ───────────────────────────────────────────────────────────
async def test_expiry_jobs_keep_records_release_capacity_and_spare_moving_lots(db, api):
    async with api.client() as farmer, api.client() as farmer2, api.client() as buyer, api.client() as staff:
        case, ships = await _accepted(api, farmer, "+919844400901")
        case2, ships2 = await _accepted(api, farmer2, "+919844400902")
        offers_before = {s.offerId: (await BuyerOffer.get(s.offerId)).remainingKg for s in ships}
        released: dict = {}
        for s in ships:
            released[s.offerId] = released.get(s.offerId, 0) + s.kg
        s2 = max(ships2, key=lambda x: x.kg)
        await _buyer_client(api, buyer, s2.buyerId, "+919844400903")
        await staff_login(api, staff, "+919844400904", PydanticObjectId(case2["fpoId"]))
        await dispatch(buyer, staff, str(s2.id))
    past = utcnow() - timedelta(minutes=1)
    await RescueCase.get_pymongo_collection().update_many(
        {"_id": {"$in": [PydanticObjectId(case["id"]), PydanticObjectId(case2["id"])]}}, {"$set": {"spoilageDeadline": past}})
    assert await workflow.expire_cases() == 1
    c1 = await RescueCase.get(PydanticObjectId(case["id"]))
    assert c1.status == "expired" and c1.expiredAt is not None
    assert [(await Shipment.get(s.id)).status for s in ships] == ["cancelled"] * len(ships)
    for oid, before in offers_before.items():
        assert (await BuyerOffer.get(oid)).remainingKg == before + released[oid]  # capacity given back, once
    assert (await RescueCase.get(PydanticObjectId(case2["id"]))).status == "in_transit"  # a truck is on the road
    assert await workflow.expire_cases() == 0
    n_offers = await BuyerOffer.find_all().count()
    await BuyerOffer.get_pymongo_collection().update_many({}, {"$set": {"validUntil": past}})
    assert await workflow.expire_offers() >= 1
    assert await BuyerOffer.find_all().count() == n_offers  # expired, never deleted
    assert await BuyerOffer.find({"status": "open"}).count() == 0


# ── Background jobs that fail ─────────────────────────────────────────────
async def test_failing_background_job_retries_with_backoff_then_fails_loudly(db):
    calls = []

    @outbox.handler("test.boom")
    async def _boom(p):
        calls.append(p)
        raise RuntimeError("partner API down")

    fpo = await Fpo.find_one({"isDemo": True})
    admin = await _admin_of(fpo.id)
    assert await outbox.enqueue("test.boom", {"fpoId": str(fpo.id)}, "test:boom:1") is True
    assert await outbox.enqueue("test.boom", {"fpoId": str(fpo.id)}, "test:boom:1") is False  # deduplicated
    assert await outbox.enqueue("fpo.alert", {"fpoId": str(fpo.id), "title": "ok", "body": "still delivered"}, "test:ok:1")
    first = await outbox.process()
    assert first == {"done": 1, "retried": 1, "failed": 0}
    ev = await OutboxEvent.find_one(OutboxEvent.dedupeKey == "test:boom:1")
    assert ev.status == "pending" and ev.nextAttemptAt > utcnow() and "partner API down" in ev.lastError
    for _ in range(outbox.MAX_ATTEMPTS - 1):
        await OutboxEvent.get_pymongo_collection().update_one({"_id": ev.id}, {"$set": {"nextAttemptAt": utcnow()}})
        await outbox.process()
    ev = await OutboxEvent.get(ev.id)
    assert ev.status == "failed" and ev.attempts == outbox.MAX_ATTEMPTS and len(calls) == outbox.MAX_ATTEMPTS
    assert await AuditLog.find({"action": "job.failed", "entityId": str(ev.id)}).count() == 1
    assert await Notification.find({"userId": admin.id, "type": "job.failed"}).count() == 1
    # failed events are not picked up again
    assert (await outbox.process()) == {"done": 0, "retried": 0, "failed": 0}


async def test_event_held_by_a_crashed_worker_is_picked_up_after_its_lock_expires(db):
    fpo = await Fpo.find_one({"isDemo": True})
    await outbox.enqueue("fpo.alert", {"fpoId": str(fpo.id), "title": "t", "body": "b"}, "test:crash:1")
    await OutboxEvent.get_pymongo_collection().update_one(
        {"dedupeKey": "test:crash:1"}, {"$set": {"status": "processing", "lockedUntil": utcnow() + timedelta(minutes=1)}})
    assert (await outbox.process())["done"] == 0  # still locked by the (crashed) worker
    await OutboxEvent.get_pymongo_collection().update_one({"dedupeKey": "test:crash:1"},
                                                          {"$set": {"lockedUntil": utcnow() - timedelta(seconds=1)}})
    assert (await outbox.process())["done"] == 1


# ── Tenant isolation on the new endpoints ─────────────────────────────────
async def test_other_fpo_and_other_buyers_cannot_touch_our_loads(db, api):
    other = await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
    async with api.client() as farmer, api.client() as intruder, api.client() as wrong_buyer, api.client() as admin:
        case, ships = await _accepted(api, farmer, "+919844401001")
        s = ships[0]
        await staff_login(api, intruder, "+919844401002", other.id, role="fpo_staff")
        book = {"vehicleNo": "AP03TX0004", "driverPhone": "+919800000005"}
        assert (await intruder.post(f"/api/v1/fpo/shipments/{s.id}/confirm-buyer", json={"note": "pretend phone call"})).status_code == 404
        assert (await intruder.post(f"/api/v1/fpo/shipments/{s.id}/book", json=book)).status_code == 404
        assert (await intruder.post(f"/api/v1/shipments/{s.id}/status",
                                    json={"status": "picked_up", "weighedKg": workflow.planned_kg(s)})).status_code == 404
        assert (await intruder.post(f"/api/v1/fpo/cases/{case['id']}/triage", json={"weighedKg": 10})).status_code == 404
        assert (await intruder.post(f"/api/v1/shipments/{s.id}/acknowledge")).status_code == 404
        assert (await intruder.post(f"/api/v1/shipments/{s.id}/disputes", json={"reason": "other", "note": "x" * 5})).status_code == 404
        other_buyer = next(b for b in await Buyer.find({"isDemo": True}).to_list() if b.id != s.buyerId)
        await _buyer_client(api, wrong_buyer, other_buyer.id, "+919844401003")
        assert (await wrong_buyer.post(f"/api/v1/loads/{s.id}/confirm")).status_code == 404
        assert (await wrong_buyer.post(f"/api/v1/shipments/{s.id}/deliver", json={"receivedKg": 1})).status_code == 404
        # only a super admin may run the job runner by hand
        await staff_login(api, admin, "+919844401004", PydanticObjectId(case["fpoId"]))
        assert (await admin.post("/api/v1/admin/jobs/run")).status_code == 403


# ── Risks the earlier audit missed ────────────────────────────────────────
async def test_grade_cannot_be_edited_after_buyers_agreed_to_it(db, api):
    async with api.client() as farmer:
        case, _ = await _accepted(api, farmer, "+919844401101")
        r = await farmer.patch(f"/api/v1/cases/{case['id']}/grade", json={"A": 90, "B": 10, "C": 0})
        assert r.status_code == 409


async def test_new_offer_event_reaches_only_the_offering_buyer(db, api):
    from app.models import BuyerOffer as BO
    from app.services.events import on_offer
    sent = []
    import app.services.events as ev_mod
    orig = ev_mod.emit

    async def capture(rooms, event, data):
        sent.append((rooms, event))
    ev_mod.emit = capture
    try:
        offer = await BO.find_one({})
        buyer = await Buyer.get(offer.buyerId)
        await on_offer(offer, buyer)
    finally:
        ev_mod.emit = orig
    assert sent == [([f"buyer:{buyer.id}", "admin"], "offer.created")]


async def test_public_preview_is_capped_and_rate_limited(db, api):
    here = {"lat": 13.55, "lng": 78.50}
    lot = {"crop": "Tomato", "qtyKg": 200, "gradeSplit": {"A": 100, "B": 0, "C": 0}, "location": here, "hoursLeft": 24}
    buyer = {"id": "b", "name": "x", "type": "retail", "location": here, "capacityKg": 100, "prices": {"A": 10},
             "receiveHours": 1}
    from app.routers import public
    public._PREVIEW_HITS.clear()
    async with api.client() as c:
        r = await c.post("/api/v1/engine/preview", json={"lot": lot, "buyers": [buyer] * 26})
        assert r.status_code == 422
        codes = [(await c.post("/api/v1/engine/preview", json={"lot": lot, "buyers": [buyer]})).status_code for _ in range(61)]
        assert codes.count(429) >= 1 and codes[0] != 429
