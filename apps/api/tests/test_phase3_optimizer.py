"""Phase 3: CP-SAT planner + independent validator. Optimality proofs against brute force, the audit's
200 kg example, adversarial and edge cases, and the stale-mandi guard."""
import copy
import itertools
import json
import random
import time
from datetime import timedelta
from pathlib import Path

import pytest

from app import engine
from app.engine.cpsat import GRADES, Allocation, Offer, Problem, Solution, Vehicle, contracted_totals, solve
from app.engine.validator import validate

DEMO = json.loads((Path(__file__).resolve().parents[1] / "app" / "seed_data" / "demo.json").read_text())


def _veh(vid, stops, hours=None, cap=1000, trip=0, per_kg=0, trips=1, expires=None, quoted=True):
    return Vehicle(id=vid, stops=tuple(stops), hours_to_stop=tuple(hours or [1.0] * len(stops)), capacity_kg=cap,
                   trip_cost_paise=trip, per_kg_paise=per_kg, max_trips=trips, expires_h=expires, quoted=quoted)


def _ok(p: Problem) -> Solution:
    s = solve(p)
    assert s.status == "OPTIMAL", s.status
    v = validate(p, s)
    assert v.ok, v.violations
    return s


# ── The audit's example ───────────────────────────────────────────────────
def test_audit_200kg_two_buyer_example_greedy_910_vs_cpsat_1670():
    """200 kg (100 A + 100 B) at the buyers' door. X: A ₹10, B ₹9, cap 100. Y: A ₹9.5 only, cap 100.
    Default costs at 0 km: handling ₹0.5/kg + transport ₹0.4/kg. No mandi (the audit valued leftovers at ₹0)."""
    loc = {"lat": 13.55, "lng": 78.5}
    lot = {"crop": "Tomato", "qtyKg": 200, "gradeSplit": {"A": 50, "B": 50, "C": 0}, "location": loc, "hoursLeft": 48}
    buyers = [{"id": "X", "name": "X", "type": "retail", "location": loc, "prices": {"A": 10, "B": 9}, "capacityKg": 100,
               "receiveHours": 0, "status": "confirmed"},
              {"id": "Y", "name": "Y", "type": "retail", "location": loc, "prices": {"A": 9.5}, "capacityKg": 100,
               "receiveHours": 0, "status": "confirmed"}]
    greedy = engine.solve(lot, buyers, 0, solver="greedy")
    assert greedy["net"] == 910 and greedy["unallocated"] == 100
    best = engine.solve(lot, buyers, 0, solver="cpsat")
    assert best["net"] == 1670 and best["netPaise"] == 167_000 and best["unallocated"] == 0
    assert {(ln["buyer"]["id"], ln["items"][0]["grade"]) for ln in best["lines"]} == {("Y", "A"), ("X", "B")}
    assert best["validation"]["ok"] and best["solverStats"]["gapPaise"] == 0
    assert round(1 - greedy["net"] / best["net"], 3) == 0.455  # the audit's "45% less value"
    # With a real mandi at ₹3/kg the greedy's leftover would at least be worth something; CP-SAT is unchanged
    assert engine.solve(lot, buyers, 3, solver="cpsat")["net"] == 1670


def test_demo_lot_greedy_is_suboptimal_and_cpsat_matches_independent_milp():
    lot = DEMO["defaultLot"]
    buyers = [{**b, "status": "confirmed"} for b in DEMO["buyers"]]
    g = engine.solve(lot, buyers, 3, solver="greedy")
    c = engine.solve(lot, buyers, 3, solver="cpsat")
    m = engine.solve(lot, buyers, 3, solver="ortools")  # SCIP/CBC MILP, a separate formulation
    assert (g["net"], c["net"], m["net"]) == (7656, 7836, 7836)
    assert c["validation"]["ok"]


# ── Optimality against exhaustive search ──────────────────────────────────
def _brute_force(p: Problem) -> int:
    """Try every split of every grade's kg over (offer, vehicle) options, the mandi and unsold. Feasibility and
    value come from the validator, which shares no code with the solver."""
    options = [(o.id, v.id) for v in p.vehicles for o in p.offers if o.id in v.stops]
    best = None
    per_grade = []
    for g in GRADES:
        n = p.supply.get(g, 0)
        slots = len(options) + 2  # + mandi + unsold
        splits = [c for c in itertools.product(range(n + 1), repeat=slots) if sum(c) == n]
        per_grade.append((g, splits))
    for combo in itertools.product(*[s for _, s in per_grade]):
        allocs, mandi, unsold, loads = [], {}, {}, {}
        for (g, _), split in zip(per_grade, combo, strict=True):
            for (oid, vid), kg in zip(options, split[:-2], strict=True):
                if kg:
                    allocs.append(Allocation(offer_id=oid, vehicle_id=vid, grade=g, kg=kg))
                    loads[vid] = loads.get(vid, 0) + kg
            mandi[g], unsold[g] = split[-2], split[-1]
        caps = {v.id: v.capacity_kg for v in p.vehicles}
        trips = {vid: -(-kg // caps[vid]) for vid, kg in loads.items()}
        s = Solution(status="OPTIMAL", allocations=allocs, mandi_kg=mandi, unsold_kg=unsold, trips=trips)
        r = validate(p, s)
        hard = [x for x in r.violations if not x.startswith("solver objective") and "worse than all-to-mandi" not in x]
        if not hard and (best is None or r.expected_net_paise > best):
            best = r.expected_net_paise
    return best


@pytest.mark.parametrize("seed", range(150))
def test_cpsat_matches_brute_force_on_random_small_instances(seed):
    rnd = random.Random(seed)
    supply = {g: rnd.randint(0, 3) for g in GRADES[:2]} | {"C": 0}
    offers = []
    for i in range(2):
        grades = rnd.sample(["A", "B"], rnd.randint(1, 2))
        offers.append(Offer(id=f"o{i}", buyer_id=f"b{i}", name=f"o{i}",
                            price_paise={g: rnd.randint(200, 1500) for g in grades}, max_kg=rnd.randint(1, 5),
                            min_kg=rnd.choice([0, 0, 2, 3]), reliability_bp=rnd.choice([10000, 9000, 7000]),
                            receive_hours=rnd.choice([0, 1, 3]), window_end_h=rnd.choice([None, 2.5, 6]),
                            loss_bp_per_hour=rnd.choice([0, 100, 400])))
    vehicles = [_veh("v0", ["o0"], [rnd.choice([0.5, 2, 9])], cap=rnd.randint(1, 4), trip=rnd.randint(0, 2000),
                     trips=rnd.randint(1, 2)),
                _veh("v1", ["o0", "o1"], [rnd.choice([0.5, 2]), rnd.choice([1, 3])], cap=rnd.randint(2, 6),
                     trip=rnd.randint(0, 3000), per_kg=rnd.choice([0, 50]))]
    p = Problem(supply=supply, offers=tuple(offers), vehicles=tuple(vehicles), mandi_paise_per_kg=rnd.choice([0, 300, 900]),
                hours_left=rnd.choice([4, 8, 30]), handling_paise_per_kg=rnd.choice([0, 50]), mandi_hours=rnd.choice([2, 5]))
    s = _ok(p)
    assert s.objective_paise == _brute_force(p)


# ── Adversarial and edge cases ────────────────────────────────────────────
def _p(offers, vehicles, supply=None, **kw):
    kw.setdefault("mandi_paise_per_kg", 300)
    kw.setdefault("hours_left", 36)
    return Problem(supply=supply or {"A": 500, "B": 300, "C": 200}, offers=tuple(offers), vehicles=tuple(vehicles), **kw)


def test_attractive_price_with_an_expensive_truck_loses_to_the_mandi():
    far = Offer("far", "b", "Far buyer", {"A": 1400}, 500)  # ₹14/kg looks great vs ₹3 at the mandi …
    p = _p([far], [_veh("t", ["far"], [6], cap=1000, trip=600_000)])  # … but the truck costs ₹6,000
    s = _ok(p)
    assert s.allocations == [] and sum(s.mandi_kg.values()) == 1000


def test_minimum_order_or_nothing():
    o = Offer("o", "b", "Needs 300 kg", {"A": 2000}, 1000, min_kg=300)
    s = _ok(_p([o], [_veh("t", ["o"])], supply={"A": 200, "B": 0, "C": 0}))
    assert s.allocations == [] and s.mandi_kg["A"] == 200
    s = _ok(_p([o], [_veh("t", ["o"])], supply={"A": 350, "B": 0, "C": 0}))
    assert sum(a.kg for a in s.allocations) == 350


def test_expired_offer_and_expired_quote_are_never_used():
    o1 = Offer("o1", "b", "expired offer", {"A": 2000}, 1000, expires_h=0.5)
    o2 = Offer("o2", "b2", "ok offer", {"A": 1000}, 1000)
    p = _p([o1, o2], [_veh("t1", ["o1"]), _veh("t2", ["o2"], expires=0.2), _veh("t3", ["o2"], trip=1000)])
    s = _ok(p)
    assert {(a.offer_id, a.vehicle_id) for a in s.allocations} == {("o2", "t3")}


def test_delivery_window_and_spoilage_deadline():
    late = Offer("late", "b", "closes at 2 h", {"A": 3000}, 1000, window_end_h=2)
    slow = Offer("slow", "b2", "opens at 40 h", {"A": 3000}, 1000, window_start_h=40)
    ok = Offer("ok", "b3", "fine", {"A": 1000}, 1000, receive_hours=2)
    p = _p([late, slow, ok], [_veh("t1", ["late"], [3]), _veh("t2", ["slow"], [1]), _veh("t3", ["ok"], [5])])
    s = _ok(p)
    assert {a.offer_id for a in s.allocations} == {"ok"}


def test_mandi_out_of_reach_leaves_kg_unsold_and_baseline_zero():
    o = Offer("o", "b", "near", {"A": 900}, 100)
    p = _p([o], [_veh("t", ["o"], [0.5])], supply={"A": 300, "B": 0, "C": 0}, hours_left=2, mandi_hours=3)
    s = _ok(p)
    assert sum(a.kg for a in s.allocations) == 100 and s.unsold_kg["A"] == 200 and s.mandi_kg["A"] == 0
    assert contracted_totals(p, s)["baselinePaise"] == 0


def test_shared_multi_stop_truck_beats_two_trucks_and_splits_cost_exactly():
    a = Offer("a", "ba", "A buyer", {"A": 1200}, 500)
    b = Offer("b", "bb", "B buyer", {"B": 1000}, 300)
    vs = [_veh("ta", ["a"], [2], trip=150_000), _veh("tb", ["b"], [2], trip=150_000),
          _veh("shared", ["a", "b"], [2, 2.5], cap=1000, trip=200_000)]
    p = _p([a, b], vs, supply={"A": 500, "B": 300, "C": 0})
    s = _ok(p)
    assert {x.vehicle_id for x in s.allocations} == {"shared"} and s.trips == {"shared": 1}
    tot = contracted_totals(p, s)
    assert sum(ln["transportPaise"] for ln in tot["lines"].values()) == 200_000


def test_vehicle_capacity_needs_two_trips_or_stays_home():
    o = Offer("o", "b", "big buyer", {"A": 1500}, 2000)
    s = _ok(_p([o], [_veh("t", ["o"], cap=400, trip=10_000, trips=2)], supply={"A": 1000, "B": 0, "C": 0}))
    assert sum(a.kg for a in s.allocations) == 800 and s.trips == {"t": 2} and s.mandi_kg["A"] == 200


def test_transit_loss_and_reliability_haircuts_change_the_choice():
    near = Offer("near", "b1", "near, proven", {"A": 1000}, 1000)
    far = Offer("far", "b2", "far, 5% loss per hour", {"A": 1100}, 1000, loss_bp_per_hour=500)
    s = _ok(_p([near, far], [_veh("t1", ["near"], [1]), _veh("t2", ["far"], [4])], supply={"A": 500, "B": 0, "C": 0}))
    assert {a.offer_id for a in s.allocations} == {"near"}
    proven = Offer("p", "b1", "proven", {"A": 1000}, 1000)
    unproven = Offer("u", "b2", "new buyer", {"A": 1050}, 1000, reliability_bp=9000)
    s = _ok(_p([proven, unproven], [_veh("t1", ["p"]), _veh("t2", ["u"])], supply={"A": 500, "B": 0, "C": 0}))
    assert {a.offer_id for a in s.allocations} == {"p"}


def test_excluded_buyer_gets_nothing_even_at_the_best_price():
    bad = Offer("bad", "b1", "2 cancels in 30 days", {"A": 5000}, 1000, excluded="2 cancellations in 30 days")
    ok = Offer("ok", "b2", "ok", {"A": 1000}, 1000)
    s = _ok(_p([bad, ok], [_veh("t1", ["bad"]), _veh("t2", ["ok"])]))
    assert all(a.offer_id == "ok" for a in s.allocations) and ("bad", "2 cancellations in 30 days") in s.excluded


def test_empty_supply_and_no_offers():
    s = _ok(_p([], [], supply={"A": 0, "B": 0, "C": 0}))
    assert s.allocations == [] and s.objective_paise == 0
    s = _ok(_p([], [], supply={"A": 10, "B": 0, "C": 0}))
    assert s.mandi_kg["A"] == 10 and s.objective_paise == 3000


def test_large_lot_and_many_offers_solve_fast_without_overflow():
    rnd = random.Random(7)
    offers = [Offer(f"o{i}", f"b{i}", f"o{i}", {g: rnd.randint(300, 20_000) for g in rnd.sample(GRADES, 2)},
                    rnd.randint(500, 50_000), min_kg=rnd.choice([0, 1000]), reliability_bp=rnd.choice([10000, 9000]),
                    receive_hours=rnd.choice([0, 2]), loss_bp_per_hour=rnd.choice([0, 50])) for i in range(40)]
    vehicles = [_veh(f"v{i}", [f"o{i}"], [rnd.uniform(0.5, 8)], cap=10_000, trip=rnd.randint(50_000, 900_000), trips=5)
                for i in range(40)]
    vehicles += [_veh(f"s{i}", [f"o{i}", f"o{i + 1}"], [2, 3], cap=12_000, trip=700_000, trips=3) for i in range(0, 38, 2)]
    p = _p(offers, vehicles, supply={"A": 120_000, "B": 50_000, "C": 30_000}, mandi_paise_per_kg=900)
    t0 = time.perf_counter()
    _ok(p)
    assert time.perf_counter() - t0 < 10


def test_same_inputs_give_the_same_plan():
    o = [Offer(f"o{i}", f"b{i}", f"o{i}", {"A": 1000, "B": 900}, 300) for i in range(4)]
    v = [_veh(f"v{i}", [f"o{i}"]) for i in range(4)]
    p = _p(o, v)
    a, b = solve(p), solve(p)
    assert [(x.offer_id, x.grade, x.kg) for x in a.allocations] == [(x.offer_id, x.grade, x.kg) for x in b.allocations]


def test_validator_catches_tampered_plans():
    o = Offer("o", "b", "buyer", {"A": 1000}, 300, min_kg=100)
    x = Offer("x", "bx", "excluded", {"A": 2000}, 300, excluded="fraud")
    p = _p([o, x], [_veh("t", ["o"], cap=200, trip=1000, trips=2), _veh("tx", ["x"])],
           supply={"A": 500, "B": 0, "C": 0})
    good = _ok(p)
    cases = {
        "more than available": lambda s: s.mandi_kg.__setitem__("A", s.mandi_kg["A"] + 1),
        "excluded": lambda s: s.allocations.append(Allocation("x", "tx", "A", 1)) or s.mandi_kg.__setitem__("A", s.mandi_kg["A"] - 1),
        "capacity": lambda s: s.trips.__setitem__("t", 1),
        "objective": lambda s: setattr(s, "objective_paise", s.objective_paise + 1),
        "unsold while mandi reachable": lambda s: (s.mandi_kg.__setitem__("A", s.mandi_kg["A"] - 1),
                                                   s.unsold_kg.__setitem__("A", 1)),
        "grade not priced": lambda s: s.allocations.append(Allocation("o", "t", "B", 1)),
    }
    for name, tamper in cases.items():
        bad = copy.deepcopy(good)
        tamper(bad)
        assert not validate(p, bad).ok, name


# ── Database: stale mandi prices and the stored plan ──────────────────────
from .conftest import needs_mongo  # noqa: E402


@needs_mongo
async def test_stale_mandi_price_blocks_planning_for_real_cases(db):
    from app.models import MandiPrice, RescueCase, utcnow
    from app.services import plans as svc
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    case.isDemo = False  # real cases get no seeded fallback
    await case.save()
    await MandiPrice.find_all().delete()
    with pytest.raises(svc.PlanError) as e:
        await svc.compute_plan(case)
    assert e.value.code == "baseline_missing"
    await MandiPrice(date=utcnow() - timedelta(days=3), meta={"market": "Madanapalle", "district": "Annamayya",
                                                              "state": "Andhra Pradesh", "commodity": "Tomato"},
                     minPrice=400, maxPrice=400, modalPrice=400).insert()
    with pytest.raises(svc.PlanError) as e:
        await svc.compute_plan(case)
    assert e.value.code == "baseline_stale"
    await MandiPrice(date=utcnow() - timedelta(hours=10), meta={"market": "Madanapalle", "district": "Annamayya",
                                                                "state": "Andhra Pradesh", "commodity": "Tomato"},
                     minPrice=500, maxPrice=500, modalPrice=500).insert()
    plan = await svc.compute_plan(case)
    assert plan.inputsSnapshot["baselinePricePerKg"] == 4.0  # ₹500/quintal − ₹1 deduction
    assert plan.validation["ok"] and plan.solver == "cpsat"


@needs_mongo
async def test_stored_plan_carries_paise_totals_validation_and_estimate_labels(db):
    from app.models import RescueCase, RescuePlan
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    plan = await RescuePlan.get(case.activePlanId)
    assert plan.netPaise == 783_600 and plan.baselinePaise == 300_000
    assert plan.transportBasis == "estimate" and all(ln.transportBasis == "estimate" for ln in plan.lines)
    assert sum(ln.netPaise for ln in plan.lines) + int(plan.mandiValue * 100) == plan.netPaise
    assert plan.inputsSnapshot["transportQuotes"] == []
