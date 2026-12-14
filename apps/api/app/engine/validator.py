"""Independent plan validator.

Checks a solved plan against the same inputs with its own plain integer arithmetic. It deliberately shares no
helper functions with engine/cpsat.py (only the input dataclasses), so a bug in the solver's model or in
its coefficient code cannot hide itself. A plan that fails any check is never shown to a farmer.

Checks:
  1. every kg of the residual has exactly one outcome (buyer, mandi or unsold) and nothing is negative
  2. a buyer only gets grades it priced; excluded buyers get nothing
  3. minimum order or nothing; never above the offer's capacity
  4. each vehicle only serves its own stops; load ≤ capacity × trips; trips ≤ allowed
  5. timing: offer and quote valid at pickup, arrival inside the delivery window, unloading done before spoilage
  6. unsold kg only when the mandi cannot be reached before spoilage
  7. the solver's reported objective equals the recomputed expected net, to the paise
  8. the plan is never worse than selling everything at the mandi (the farmer's do-nothing option)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .cpsat import Problem, Solution

_G = ("A", "B", "C")
_BP = 10_000


@dataclass
class ValidationResult:
    ok: bool
    violations: list[str] = field(default_factory=list)
    expected_net_paise: int = 0
    mandi_only_paise: int = 0

    def as_dict(self) -> dict:
        return {"ok": self.ok, "violations": self.violations, "expectedNetPaise": self.expected_net_paise,
                "mandiOnlyPaise": self.mandi_only_paise}


def _hours(v, oid):
    for i, s in enumerate(v.stops):
        if s == oid:
            return v.hours_to_stop[i]
    return None


def validate(p: Problem, s: Solution) -> ValidationResult:
    bad: list[str] = []
    offers = {o.id: o for o in p.offers}
    vehicles = {v.id: v for v in p.vehicles}
    mandi_ok = p.load_hours + p.mandi_hours <= p.hours_left

    # 1. conservation
    for g in _G:
        to_buyers = sum(a.kg for a in s.allocations if a.grade == g)
        mk, uk = s.mandi_kg.get(g, 0), s.unsold_kg.get(g, 0)
        if min(mk, uk) < 0 or any(a.kg <= 0 for a in s.allocations if a.grade == g):
            bad.append(f"grade {g}: negative or zero quantity")
        if to_buyers + mk + uk != p.supply.get(g, 0):
            bad.append(f"grade {g}: {to_buyers}+{mk}+{uk} kg planned but {p.supply.get(g, 0)} kg available")
        # 6. unsold only when the mandi is out of reach
        if uk > 0 and mandi_ok and p.mandi_paise_per_kg > 0:
            bad.append(f"grade {g}: {uk} kg left unsold although the mandi is reachable")
        if mk > 0 and not mandi_ok:
            bad.append(f"grade {g}: {mk} kg sent to a mandi that cannot be reached before spoilage")

    per_offer: dict[str, int] = {}
    per_vehicle: dict[str, int] = {}
    expected = 0
    for a in s.allocations:
        o, v = offers.get(a.offer_id), vehicles.get(a.vehicle_id)
        if o is None or v is None:
            bad.append(f"unknown offer or vehicle in {a}")
            continue
        # 2. grade + exclusion
        if a.grade not in o.price_paise:
            bad.append(f"{o.name} gets grade {a.grade} it did not price")
        if o.excluded:
            bad.append(f"{o.name} is excluded ({o.excluded}) but gets {a.kg} kg")
        # 4. route
        h = _hours(v, o.id)
        if h is None:
            bad.append(f"vehicle {v.id} does not stop at {o.name}")
            continue
        # 5. timing (own arithmetic)
        pickup = p.load_hours
        if o.expires_h is not None and o.expires_h < pickup:
            bad.append(f"{o.name}: offer expires before pickup")
        if v.expires_h is not None and v.expires_h < pickup:
            bad.append(f"vehicle {v.id}: quote expires before pickup")
        arrival = pickup + h
        begin = arrival if o.window_start_h is None else max(arrival, o.window_start_h)
        if o.window_end_h is not None and begin > o.window_end_h:
            bad.append(f"{o.name}: arrives at {begin:.2f} h, window closes at {o.window_end_h:g} h")
        if begin + o.receive_hours > p.hours_left:
            bad.append(f"{o.name}: unloading ends at {begin + o.receive_hours:.2f} h, spoils at {p.hours_left:g} h")
        per_offer[o.id] = per_offer.get(o.id, 0) + a.kg
        per_vehicle[v.id] = per_vehicle.get(v.id, 0) + a.kg
        if a.grade in o.price_paise:
            loss = min(o.max_loss_bp, -(-o.loss_bp_per_hour * h // 1)) if o.loss_bp_per_hour else 0
            loss = int(loss)
            unit = (o.price_paise[a.grade] * (_BP - loss) * o.reliability_bp) // (_BP * _BP)
            expected += a.kg * (unit - p.handling_paise_per_kg - v.per_kg_paise)

    # 3. min / max per offer
    for oid, kg in per_offer.items():
        o = offers[oid]
        if kg > o.max_kg:
            bad.append(f"{o.name}: {kg} kg above capacity {o.max_kg} kg")
        if kg < o.min_kg:
            bad.append(f"{o.name}: {kg} kg below minimum order {o.min_kg} kg")

    # 4. capacity × trips
    for vid, kg in per_vehicle.items():
        v = vehicles[vid]
        t = s.trips.get(vid, 0)
        if t > v.max_trips:
            bad.append(f"vehicle {vid}: {t} trips, only {v.max_trips} allowed")
        if kg > v.capacity_kg * t:
            bad.append(f"vehicle {vid}: {kg} kg on {t} trip(s) of {v.capacity_kg} kg")
    for vid, t in s.trips.items():
        if t < 0 or vid not in vehicles:
            bad.append(f"vehicle {vid}: invalid trips {t}")
        else:
            expected -= t * vehicles[vid].trip_cost_paise

    mandi_kg = sum(s.mandi_kg.get(g, 0) for g in _G)
    expected += mandi_kg * p.mandi_paise_per_kg

    # 7. objective
    if s.objective_paise != expected:
        bad.append(f"solver objective {s.objective_paise} ≠ recomputed {expected} paise")

    # 8. never worse than the do-nothing option
    mandi_only = sum(p.supply.values()) * p.mandi_paise_per_kg if mandi_ok else 0
    if expected < mandi_only:
        bad.append(f"plan expected {expected} paise is worse than all-to-mandi {mandi_only} paise")

    return ValidationResult(ok=not bad, violations=bad, expected_net_paise=expected, mandi_only_paise=mandi_only)
