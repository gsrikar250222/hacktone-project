"""DARE planner: OR-Tools CP-SAT over integer kg and integer paise.

Decision: how many kg of each grade go to each buyer offer on which vehicle, how many go to the local mandi,
and how many trips each vehicle makes, so that the farmer's EXPECTED net receipt is as large as possible.

    Sets      g ∈ grades, b ∈ offers, v ∈ vehicles (transport quotes or labelled estimates), m = local mandi
    Vars      x[g,b,v] ∈ ℤ≥0   kg of grade g to offer b carried by vehicle v (only where v stops at b and the
                               timing works: load + travel ≤ window end, start + unload ≤ spoilage, offer
                               and quote still valid at pickup)
              m[g] ∈ ℤ≥0       kg of grade g sold at the mandi (fallback, unlimited)
              u[g] ∈ ℤ≥0       kg left unsold (worth 0; only chosen when the mandi cannot be reached in time)
              y[b] ∈ {0,1}     offer b is used;  n[v] ∈ {0..maxTrips_v} trips of vehicle v
    Max       Σ x[g,b,v]·e[g,b,v] + Σ m[g]·mandi − Σ n[v]·tripCost_v
              e[g,b,v] = ⌊price[g,b]·(1 − loss[b,v])·reliability[b]⌋ − handling − perKgTransport_v   (paise/kg)
    s.t.      Σ_b,v x[g,b,v] + m[g] + u[g] = supply[g]                every kg gets an outcome
              min_b·y[b] ≤ Σ_g,v x[g,b,v] ≤ max_b·y[b]                  minimum order or nothing; capacity
              Σ_g,b x[g,b,v] ≤ capacity_v·n[v]                          vehicle capacity per trip
              x[g,b,v] = 0 when b has no price for g, b is excluded, or (b,v) is infeasible in time

Kilograms already picked up or delivered are not in `supply` (they are frozen upstream), so a re-plan only
ever moves the residual. Every plan is then checked by engine/validator.py, which shares no code with this
file, before anyone sees it.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

GRADES = ("A", "B", "C")
BP = 10_000


@dataclass(frozen=True)
class Offer:
    id: str
    buyer_id: str
    name: str
    price_paise: dict[str, int]             # grade → paise per kg (only grades the buyer takes)
    max_kg: int
    min_kg: int = 0
    reliability_bp: int = BP                # 10000 = proven buyer; < 10000 haircut for unproven ones
    receive_hours: float = 0.0
    window_start_h: float | None = None     # hours from now when the buyer starts receiving
    window_end_h: float | None = None       # last hour the buyer accepts a delivery
    expires_h: float | None = None          # offer validity, hours from now
    loss_bp_per_hour: int = 0               # expected transit loss (basis points of value per travel hour)
    max_loss_bp: int = 3_000
    excluded: str | None = None             # hard exclusion reason (e.g. 2 cancellations in 30 days)
    buyer_type: str = "retail"


@dataclass(frozen=True)
class Vehicle:
    id: str
    stops: tuple[str, ...]                  # offer ids this vehicle/route can deliver to
    hours_to_stop: tuple[float, ...]        # travel hours from the farm to each stop (same order)
    capacity_kg: int
    trip_cost_paise: int = 0                # quoted price per trip (fixed)
    per_kg_paise: int = 0                   # variable cost (used by estimates: ₹/kg formula)
    max_trips: int = 1
    expires_h: float | None = None          # quote validity, hours from now
    quoted: bool = True                     # False = estimate from the FPO's rate formula, shown as such
    transporter_id: str | None = None
    km_to_stop: tuple[float, ...] = ()


@dataclass(frozen=True)
class Problem:
    supply: dict[str, int]                  # residual kg per grade
    offers: tuple[Offer, ...]
    vehicles: tuple[Vehicle, ...]
    mandi_paise_per_kg: int                 # net at the local mandi after its deductions (baseline)
    hours_left: float                       # until spoilage
    load_hours: float = 1.0                 # loading before departure
    handling_paise_per_kg: int = 0
    mandi_hours: float = 2.0                # time to reach the local mandi
    time_limit_s: float = 10.0


@dataclass
class Allocation:
    offer_id: str
    vehicle_id: str
    grade: str
    kg: int


@dataclass
class Solution:
    status: str                             # OPTIMAL | FEASIBLE | INFEASIBLE | MODEL_INVALID | UNKNOWN
    allocations: list[Allocation] = field(default_factory=list)
    mandi_kg: dict[str, int] = field(default_factory=dict)
    unsold_kg: dict[str, int] = field(default_factory=dict)
    trips: dict[str, int] = field(default_factory=dict)
    objective_paise: int = 0                # expected net (with reliability and transit-loss haircuts)
    best_bound_paise: int = 0
    wall_s: float = 0.0
    excluded: list[tuple[str, str]] = field(default_factory=list)   # (offer id, reason)


def stop_hours(v: Vehicle, offer_id: str) -> float | None:
    for s, h in zip(v.stops, v.hours_to_stop, strict=True):
        if s == offer_id:
            return h
    return None


def timing_reason(p: Problem, o: Offer, v: Vehicle) -> str | None:
    """None if vehicle v can deliver to offer o in time; otherwise the reason it cannot."""
    h = stop_hours(v, o.id)
    if h is None:
        return "vehicle does not stop here"
    if v.expires_h is not None and v.expires_h < p.load_hours:
        return "transport quote expires before pickup"
    if o.expires_h is not None and o.expires_h < p.load_hours:
        return "offer expires before pickup"
    arrive = p.load_hours + h
    start = max(arrive, o.window_start_h or 0.0)
    if o.window_end_h is not None and start > o.window_end_h:
        return f"arrives after the buyer's window closes ({o.window_end_h:g} h)"
    if start + o.receive_hours > p.hours_left:
        return f"needs {start + o.receive_hours:.1f} h, only {p.hours_left:g} h before spoilage"
    return None


def loss_bp(o: Offer, v: Vehicle) -> int:
    h = stop_hours(v, o.id) or 0.0
    return min(o.max_loss_bp, int(math.ceil(o.loss_bp_per_hour * h)))


def expected_paise_per_kg(p: Problem, o: Offer, v: Vehicle, g: str) -> int:
    price = o.price_paise[g]
    value = price * (BP - loss_bp(o, v)) * o.reliability_bp // (BP * BP)
    return value - p.handling_paise_per_kg - v.per_kg_paise


def mandi_reachable(p: Problem) -> bool:
    return p.load_hours + p.mandi_hours <= p.hours_left


def solve(p: Problem) -> Solution:
    from ortools.sat.python import cp_model

    t0 = time.perf_counter()
    model = cp_model.CpModel()
    sol = Solution(status="UNKNOWN")
    offers = {o.id: o for o in p.offers}
    for o in p.offers:
        if o.excluded:
            sol.excluded.append((o.id, o.excluded))

    x: dict[tuple[str, str, str], cp_model.IntVar] = {}
    coef: dict[tuple[str, str, str], int] = {}
    for v in p.vehicles:
        cap_total = v.capacity_kg * v.max_trips
        for oid in v.stops:
            o = offers.get(oid)
            if o is None or o.excluded or timing_reason(p, o, v) is not None:
                continue
            for g in GRADES:
                if g not in o.price_paise or p.supply.get(g, 0) <= 0:
                    continue
                ub = min(p.supply[g], o.max_kg, cap_total)
                if ub <= 0:
                    continue
                x[g, oid, v.id] = model.NewIntVar(0, ub, f"x_{g}_{oid}_{v.id}")
                coef[g, oid, v.id] = expected_paise_per_kg(p, o, v, g)

    mandi_ok = mandi_reachable(p)
    m = {g: model.NewIntVar(0, p.supply.get(g, 0) if mandi_ok else 0, f"m_{g}") for g in GRADES}
    u = {g: model.NewIntVar(0, p.supply.get(g, 0), f"u_{g}") for g in GRADES}
    for g in GRADES:
        model.Add(sum(var for (gg, _, _), var in x.items() if gg == g) + m[g] + u[g] == p.supply.get(g, 0))

    y = {}
    for o in p.offers:
        vars_b = [var for (_, oid, _), var in x.items() if oid == o.id]
        if not vars_b:
            continue
        y[o.id] = model.NewBoolVar(f"y_{o.id}")
        load = sum(vars_b)
        model.Add(load <= o.max_kg * y[o.id])
        model.Add(load >= max(o.min_kg, 1) * y[o.id])

    n = {}
    for v in p.vehicles:
        vars_v = [var for (_, _, vid), var in x.items() if vid == v.id]
        if not vars_v:
            continue
        n[v.id] = model.NewIntVar(0, v.max_trips, f"n_{v.id}")
        model.Add(sum(vars_v) <= v.capacity_kg * n[v.id])

    vehicles = {v.id: v for v in p.vehicles}
    model.Maximize(sum(coef[k] * var for k, var in x.items()) + sum(p.mandi_paise_per_kg * m[g] for g in GRADES)
                   - sum(vehicles[vid].trip_cost_paise * nv for vid, nv in n.items()))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = p.time_limit_s
    solver.parameters.num_workers = 1  # deterministic: the same snapshot always gives the same plan
    status = solver.Solve(model)
    sol.status = solver.StatusName(status)
    sol.wall_s = round(time.perf_counter() - t0, 4)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return sol
    sol.objective_paise = int(round(solver.ObjectiveValue()))
    sol.best_bound_paise = int(round(solver.BestObjectiveBound()))
    for (g, oid, vid), var in sorted(x.items()):
        kg = solver.Value(var)
        if kg > 0:
            sol.allocations.append(Allocation(offer_id=oid, vehicle_id=vid, grade=g, kg=kg))
    sol.mandi_kg = {g: solver.Value(m[g]) for g in GRADES}
    sol.unsold_kg = {g: solver.Value(u[g]) for g in GRADES}
    # Report the fewest trips that carry each vehicle's load. With a zero trip cost the solver is free to pick
    # any trip count; with a positive one it already picks the minimum, so the objective is unchanged.
    loads: dict[str, int] = {}
    for a in sol.allocations:
        loads[a.vehicle_id] = loads.get(a.vehicle_id, 0) + a.kg
    sol.trips = {vid: -(-kg // vehicles[vid].capacity_kg) for vid, kg in loads.items()}
    return sol


def contracted_totals(p: Problem, sol: Solution) -> dict:
    """Plain totals without haircuts (what the buyers' prices add up to if everything goes to plan), split
    per offer so the plan can show one line per buyer. Shared trip costs are split by kg (largest remainder)."""
    offers = {o.id: o for o in p.offers}
    vehicles = {v.id: v for v in p.vehicles}
    per: dict[str, dict] = {}
    for a in sol.allocations:
        o, v = offers[a.offer_id], vehicles[a.vehicle_id]
        line = per.setdefault(a.offer_id, {"items": {}, "kg": 0, "grossPaise": 0, "handlingPaise": 0,
                                           "transportPaise": 0, "vehicles": set()})
        it = line["items"].setdefault(a.grade, {"kg": 0, "pricePaise": o.price_paise[a.grade], "grossPaise": 0,
                                                "transportPaise": 0, "handlingPaise": 0})
        it["kg"] += a.kg
        it["grossPaise"] += a.kg * o.price_paise[a.grade]
        it["handlingPaise"] += a.kg * p.handling_paise_per_kg
        it["transportPaise"] += a.kg * v.per_kg_paise
        line["kg"] += a.kg
        line["vehicles"].add(a.vehicle_id)
    # Fixed trip costs, shared by kg across the stops of each vehicle.
    for vid, trips in sol.trips.items():
        cost = vehicles[vid].trip_cost_paise * trips
        loads = [(a.offer_id, a.grade, a.kg) for a in sol.allocations if a.vehicle_id == vid]
        total = sum(kg for *_, kg in loads)
        if not total or not cost:
            continue
        shares = [cost * kg // total for *_, kg in loads]
        rem = cost - sum(shares)
        order = sorted(range(len(loads)), key=lambda i: (cost * loads[i][2]) % total, reverse=True)
        for i in order[:rem]:
            shares[i] += 1
        for (oid, g, _), sh in zip(loads, shares, strict=True):
            per[oid]["items"][g]["transportPaise"] += sh
    for line in per.values():
        for it in line["items"].values():
            line["grossPaise"] += it["grossPaise"]
            line["handlingPaise"] += it["handlingPaise"]
            line["transportPaise"] += it["transportPaise"]
        line["netPaise"] = line["grossPaise"] - line["handlingPaise"] - line["transportPaise"]
        line["vehicles"] = sorted(line["vehicles"])
    mandi_kg = sum(sol.mandi_kg.values())
    buyers_net = sum(ln["netPaise"] for ln in per.values())
    return {"lines": per, "mandiKg": mandi_kg, "mandiValuePaise": mandi_kg * p.mandi_paise_per_kg,
            "unsoldKg": sum(sol.unsold_kg.values()), "buyersNetPaise": buyers_net,
            "netPaise": buyers_net + mandi_kg * p.mandi_paise_per_kg,
            "baselinePaise": sum(p.supply.values()) * p.mandi_paise_per_kg if mandi_reachable(p) else 0}
