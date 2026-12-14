"""Versioned plans on real MongoDB: seed → plan → accept → buyer cancels → re-plan."""
from datetime import timedelta

import pytest
from pymongo.errors import WriteError

from app.models import BuyerOffer, RescueCase, RescuePlan, Shipment, utcnow
from app.services import plans as svc

from .conftest import needs_mongo

pytestmark = needs_mongo


async def _live_case():
    return await RescueCase.find_one(RescueCase.caseNo == "HR-1041")


async def test_seeded_plan_matches_demo(db):
    case = await _live_case()
    assert case.status == "plan_ready"
    plan = await RescuePlan.get(case.activePlanId)
    # CP-SAT (default) beats the greedy ₹7,656 on the demo lot: A→FreshMart, B→Namma, C→Sri Balaji
    assert (plan.version, plan.net, plan.baseline, plan.extra) == (1, 7836, 3000, 4836)
    assert plan.solver == "cpsat" and plan.validation["ok"] and plan.solverStats["status"] == "OPTIMAL"
    # traceability: baseline came from a stored mandi price, every offer is snapshotted
    snap = plan.inputsSnapshot
    assert snap["baselineSource"]["market"] == "Madanapalle"
    assert snap["baselineSource"]["modalPricePerQuintal"] == 400
    assert len(snap["offers"]) == 6 and snap["costSettings"]["handlingPerKg"] == 0.5


async def test_accept_is_idempotent_and_reserves_capacity(db):
    case = await _live_case()
    plan, ships = await svc.accept_plan(case, 1)
    assert plan.status == "accepted" and len(ships) == 3
    _plan2, ships2 = await svc.accept_plan(await _live_case(), 1)
    assert [s.id for s in ships2] == [s.id for s in ships]
    namma = next(s for s in ships if s.kg == 300)
    offer = await BuyerOffer.get(namma.offerId)
    assert offer.remainingKg == 0


async def test_buyer_cancel_creates_new_version_and_keeps_old(db):
    case = await _live_case()
    _, ships = await svc.accept_plan(case, 1)
    plan1 = await RescuePlan.find_one(RescuePlan.caseId == case.id, RescuePlan.version == 1)
    namma_line = next(ln for ln in plan1.lines if ln.buyerName == "Namma HoReCa Supply")
    namma_ship = next(s for s in ships if s.buyerId == namma_line.buyerId)

    v2, _ = await svc.buyer_cancel(namma_ship, "truck unavailable")
    assert (v2.version, v2.trigger, v2.net) == (2, "buyer_cancelled", 7440)
    assert any(r.buyerName == "Namma HoReCa Supply" and r.reason == "Cancelled by buyer" for r in v2.rejected)
    old = await RescuePlan.get(plan1.id)
    assert old.status == "accepted" and old.net == 7836  # history kept, never overwritten

    _, new_ships = await svc.accept_plan(await _live_case(), 2)
    active = await Shipment.find(Shipment.caseId == case.id, {"status": "assigned"}).to_list()
    assert {s.id for s in active} == {s.id for s in new_ships}
    assert sum(s.kg for s in active) == 1000
    # Capacity is consistent: FreshMart took all 500 kg of its offer
    fm = next(s for s in new_ships if s.kg == 500)
    assert (await BuyerOffer.get(fm.offerId)).remainingKg == 0


async def test_stale_version_cannot_be_accepted(db):
    case = await _live_case()
    await svc.build_plan(case, trigger="manual")
    with pytest.raises(svc.PlanError) as e:
        await svc.accept_plan(await _live_case(), 1)
    assert e.value.code == "stale_plan"


async def test_no_feasible_plan_never_invents_buyers(db):
    case = await _live_case()
    case.spoilageDeadline = utcnow() + timedelta(minutes=30)
    await case.save()
    plan = await svc.build_plan(case, trigger="manual")
    assert plan.feasible is False and plan.lines == [] and plan.unallocatedKg == 1000
    assert (await _live_case()).status == "no_feasible_plan"
    with pytest.raises(svc.PlanError):
        await svc.accept_plan(await _live_case(), plan.version)


async def test_expired_or_unverified_offers_are_ignored(db):
    case = await _live_case()
    await BuyerOffer.find_all().update({"$set": {"validUntil": utcnow() - timedelta(minutes=1)}})
    plan = await svc.build_plan(case, trigger="manual")
    assert plan.feasible is False and plan.inputsSnapshot["offers"] == []


async def test_database_validator_rejects_bad_documents(db):
    database, _ = db
    with pytest.raises(WriteError):
        await database.rescue_cases.insert_one({"caseNo": "bad", "qtyKg": -1})
    with pytest.raises(WriteError):
        await database.users.insert_one({"phone": "12345", "role": "farmer", "createdAt": utcnow(),
                                         "updatedAt": utcnow(), "isDemo": False})


async def test_case_numbers_continue_after_seed(db):
    assert await svc.next_case_no() == "HR-1042"
