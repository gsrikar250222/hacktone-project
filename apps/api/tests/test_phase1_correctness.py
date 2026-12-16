"""Phase 1: tenant isolation, idempotency, atomic transactions, offers kept (no TTL), residual quantity."""
import asyncio
from datetime import timedelta

import pytest
from beanie import PydanticObjectId

from app.models import (
    Buyer,
    BuyerOffer,
    Farmer,
    Fpo,
    GeoPoint,
    OrgBuyerLink,
    Payment,
    RescueCase,
    RescuePlan,
    Shipment,
    User,
    utcnow,
)
from app.services import plans as svc

from .conftest import needs_mongo
from .helpers import DEMO_FPO_LOC, Api, dispatch

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


async def _fpo_user(api, c, phone: str, fpo_id, role: str = "fpo_admin") -> User:
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role, u.fpoId = role, fpo_id
    await u.save()
    return u


async def _buyer_login(api, c, name: str, phone: str) -> Buyer:
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role = "buyer"
    await u.save()
    b = await Buyer.find_one(Buyer.businessName == name)
    b.userId = u.id
    await b.save()
    return b


async def _second_fpo() -> Fpo:
    return await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()


async def _farmer_case(api, c, phone="+919822200001", qty=1000):
    fpo = (await c.get("/api/v1/fpos")).json()[0]
    await api.farmer(c, phone, fpo["id"])
    r = await c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": qty, "reason": "buyer_cancelled",
                                            "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})
    assert r.status_code == 201, r.text
    return fpo, r.json()


# ── Tenant isolation ──────────────────────────────────────────────────────
async def test_other_fpo_admin_cannot_change_our_buyers_or_see_our_offers(db, api):
    demo_fpo = await Fpo.find_one({"isDemo": True})
    other = await _second_fpo()
    async with api.client() as c:
        await _fpo_user(api, c, "+919822200010", other.id)
        rows = (await c.get("/api/v1/fpo/buyers")).json()
        assert rows == []  # no links yet: none of the demo FPO's buyers, offers or prices
        unlinked = (await c.get("/api/v1/fpo/buyers?scope=unlinked")).json()
        assert len(unlinked) == 6 and all(r["openOffers"] == [] and r["verified"] is False for r in unlinked)
        fm = await Buyer.find_one(Buyer.businessName == "FreshMart Retail")
        # Suspending FreshMart in the other FPO only affects the other FPO
        r = await c.post(f"/api/v1/fpo/buyers/{fm.id}", json={"action": "suspend"})
        assert r.status_code == 200 and r.json()["linkStatus"] == "suspended"
        # Verification needs written evidence
        assert (await c.post(f"/api/v1/fpo/buyers/{fm.id}", json={"action": "verify"})).status_code == 422
    ours = await OrgBuyerLink.find_one(OrgBuyerLink.fpoId == demo_fpo.id, OrgBuyerLink.buyerId == fm.id)
    assert ours.status == "verified"
    assert (await Buyer.get(fm.id)).status == "active"
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    plan = await svc.compute_plan(case)
    assert any(ln.buyerName == "FreshMart Retail" for ln in plan.lines)


async def test_buyer_verified_by_another_fpo_is_never_used_for_our_lots(db, api):
    demo_fpo = await Fpo.find_one({"isDemo": True})
    other = await _second_fpo()
    fm = await Buyer.find_one(Buyer.businessName == "FreshMart Retail")
    await OrgBuyerLink.find(OrgBuyerLink.fpoId == demo_fpo.id, OrgBuyerLink.buyerId == fm.id).delete()
    await OrgBuyerLink(fpoId=other.id, buyerId=fm.id, status="verified", evidence="other fpo").insert()
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    plan = await svc.compute_plan(case)
    assert all(ln.buyerName != "FreshMart Retail" for ln in plan.lines)
    assert all(o["buyerName"] != "FreshMart Retail" for o in plan.inputsSnapshot["offers"])


async def test_other_fpo_staff_cannot_read_our_cases_or_plans(db, api):
    other = await _second_fpo()
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    async with api.client() as c:
        await _fpo_user(api, c, "+919822200011", other.id, role="fpo_staff")
        assert (await c.get(f"/api/v1/cases/{case.id}")).status_code == 404
        assert (await c.get(f"/api/v1/fpo/cases/{case.id}/plans")).status_code == 404
        assert (await c.get("/api/v1/fpo/cases")).json()["total"] == 0
        assert (await c.post(f"/api/v1/cases/{case.id}/plan")).status_code == 404


async def test_farmer_membership_must_be_approved_in_staff_assisted_mode(db, api):
    fpo = await Fpo.find_one({"isDemo": True})
    fpo.settings.requireTriage = True
    await fpo.save()
    async with api.client() as c, api.client() as admin:
        _, case = await _farmer_case(api, c, "+919822200012")
        r = await c.post(f"/api/v1/cases/{case['id']}/plan")
        assert r.status_code == 409 and r.json()["error"]["code"] == "membership_pending"
        await _fpo_user(api, admin, "+919822200013", fpo.id)
        farmer = await Farmer.find_one(Farmer.id == PydanticObjectId(case["farmerId"]))
        assert (await admin.post(f"/api/v1/fpo/farmers/{farmer.id}/membership", json={"action": "approve"})).status_code == 200
        assert (await Farmer.get(farmer.id)).membershipStatus == "approved"


# ── Idempotency ───────────────────────────────────────────────────────────
async def test_idempotency_key_replays_first_response(db, api):
    async with api.client() as c:
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        await api.farmer(c, "+919822200020", fpo["id"])
        body = {"confirmed": True, "crop": "Tomato", "qtyKg": 500, "reason": "unsold", "hoursLeft": 30, "grade": {"A": 50, "B": 30, "C": 20}}
        h = {"Idempotency-Key": "case-key-0001"}
        r1 = await c.post("/api/v1/cases", json=body, headers=h)
        r2 = await c.post("/api/v1/cases", json=body, headers=h)
        assert r1.status_code == r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"] and r2.headers.get("idempotent-replayed") == "true"
        r3 = await c.post("/api/v1/cases", json={"confirmed": True, **body, "qtyKg": 501}, headers=h)
        assert r3.status_code == 422  # same key, different request
    assert await RescueCase.find(RescueCase.qtyKg == 500).count() == 1


async def test_client_draft_id_dedupes_offline_replays_without_a_key(db, api):
    async with api.client() as c:
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        await api.farmer(c, "+919822200021", fpo["id"])
        body = {"confirmed": True, "crop": "Tomato", "qtyKg": 444, "reason": "unsold", "hoursLeft": 30,
                "grade": {"A": 50, "B": 30, "C": 20}, "clientDraftId": "draft-abc-123"}
        rs = await asyncio.gather(*[c.post("/api/v1/cases", json=body) for _ in range(3)])
        assert all(r.status_code == 201 for r in rs)
        assert len({r.json()["id"] for r in rs}) == 1
    assert await RescueCase.find(RescueCase.qtyKg == 444).count() == 1


# ── Atomic transactions + concurrency ─────────────────────────────────────
async def test_concurrent_accepts_reserve_capacity_once(db):
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    before = {o.id: o.remainingKg for o in await BuyerOffer.find_all().to_list()}
    results = await asyncio.gather(*[svc.accept_plan(await RescueCase.get(case.id), 1) for _ in range(4)],
                                   return_exceptions=True)
    ok = [r for r in results if not isinstance(r, Exception)]
    assert ok and all({s.id for s in r[1]} == {s.id for s in ok[0][1]} for r in ok)
    assert await Shipment.find(Shipment.caseId == case.id).count() == 3
    after = {o.id: o.remainingKg for o in await BuyerOffer.find_all().to_list()}
    assert sum(before.values()) - sum(after.values()) == 1000  # reserved exactly once


async def test_accept_rolls_back_completely_when_one_buyer_lost_capacity(db):
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    plan = await RescuePlan.get(case.activePlanId)
    last = plan.lines[-1]
    await BuyerOffer.get_pymongo_collection().update_one({"_id": last.offerId}, {"$set": {"remainingKg": 1}})
    before = {o.id: o.remainingKg for o in await BuyerOffer.find_all().to_list()}
    with pytest.raises(svc.PlanError) as e:
        await svc.accept_plan(case, plan.version)
    assert e.value.code == "capacity_changed"
    assert {o.id: o.remainingKg for o in await BuyerOffer.find_all().to_list()} == before  # nothing held
    assert await Shipment.find(Shipment.caseId == case.id).count() == 0
    assert (await RescuePlan.get(plan.id)).status == "proposed"
    assert (await RescueCase.get(case.id)).status == "plan_ready"


async def test_concurrent_cancellations_release_capacity_once(db):
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    _, ships = await svc.accept_plan(case, 1)
    s = ships[0]
    remaining_before = (await BuyerOffer.get(s.offerId)).remainingKg
    results = await asyncio.gather(*[svc.buyer_cancel(await Shipment.get(s.id), "no truck") for _ in range(5)],
                                   return_exceptions=True)
    assert not [r for r in results if isinstance(r, Exception)]
    assert sum(1 for _, changed in results if changed) == 1
    assert (await BuyerOffer.get(s.offerId)).remainingKg == remaining_before + s.kg
    assert await RescuePlan.find(RescuePlan.caseId == case.id).count() == 2  # one re-plan, not five


async def test_concurrent_delivery_creates_one_payment(db, api):
    async with api.client() as farmer, api.client() as fm, api.client() as staff:
        _, case = await _farmer_case(api, farmer, "+919822200030")
        await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
        await _buyer_login(api, fm, "FreshMart Retail", "+919822200031")
        await _fpo_user(api, staff, "+919822200032", PydanticObjectId(case["fpoId"]), "fpo_staff")
        load = (await fm.get("/api/v1/loads")).json()[0]
        await dispatch(fm, staff, load["id"])
        rs = await asyncio.gather(*[fm.post(f"/api/v1/shipments/{load['id']}/deliver", json={"receivedKg": load["kg"]})
                                    for _ in range(4)])
        codes = sorted(r.status_code for r in rs)
        assert codes.count(200) == 1 and set(codes[1:]) == {409}
        # ...and so does a concurrent double acknowledgement: one settlement, one payment
        rs = await asyncio.gather(*[farmer.post(f"/api/v1/shipments/{load['id']}/acknowledge") for _ in range(4)])
        assert all(r.status_code == 200 for r in rs), [r.text for r in rs]
    assert await Payment.find(Payment.shipmentId == PydanticObjectId(load["id"])).count() == 1


# ── Offers are never deleted ──────────────────────────────────────────────
async def test_offers_have_no_ttl_and_expired_offers_are_kept_but_unused(db):
    database, _ = db
    idx = await (await database.buyer_offers.list_indexes()).to_list()
    assert not any("expireAfterSeconds" in i for i in idx)
    await BuyerOffer.find_all().update({"$set": {"validUntil": utcnow() - timedelta(minutes=5)}})
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    plan = await svc.compute_plan(case)
    assert plan.feasible is False
    assert await BuyerOffer.find_all().count() == 6  # still there as evidence


# ── Residual quantity ─────────────────────────────────────────────────────
async def test_replan_after_cancel_only_plans_the_residual_and_never_touches_picked_up_loads(db):
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    _, ships = await svc.accept_plan(case, 1)
    picked = max(ships, key=lambda s: s.kg)
    await Shipment.get_pymongo_collection().update_one({"_id": picked.id}, {"$set": {"status": "picked_up"}})
    other = next(s for s in ships if s.id != picked.id)
    plan2, changed = await svc.buyer_cancel(await Shipment.get(other.id), "closed today")
    assert changed
    q = plan2.inputsSnapshot["quantities"]
    assert q["frozenKg"] == picked.kg and q["residualKg"] == 1000 - picked.kg
    assert sum(ln.kg for ln in plan2.lines) + plan2.unallocatedKg == 1000 - picked.kg
    # A picked-up load cannot be cancelled by the buyer
    with pytest.raises(svc.PlanError) as e:
        await svc.buyer_cancel(await Shipment.get(picked.id), "changed my mind")
    assert e.value.code == "not_cancellable"
    # Accepting the new version leaves the truck on the road alone
    if plan2.feasible:
        await svc.accept_plan(await RescueCase.get(case.id), plan2.version)
    assert (await Shipment.get(picked.id)).status == "picked_up"


async def test_case_without_fpo_cannot_be_planned(db, api):
    async with api.client() as c:
        await api.farmer(c, "+919822200040", None)
        r = await c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 100, "reason": "unsold", "hoursLeft": 30,
                                                "grade": {"A": 50, "B": 30, "C": 20}, "lat": DEMO_FPO_LOC["lat"],
                                                "lng": DEMO_FPO_LOC["lng"]})
        assert r.status_code == 201
        p = await c.post(f"/api/v1/cases/{r.json()['id']}/plan")
        assert p.status_code == 409 and p.json()["error"]["code"] == "fpo_required"
