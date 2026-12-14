"""Bridge between the API's lot/buyer dictionaries (the same shape the greedy engine uses) and the CP-SAT
planner. Money is converted to integer paise once, here; the result carries both paise (exact) and rupees
(display) so existing screens keep working."""
from __future__ import annotations

import math

from . import cpsat
from .greedy import COSTS, CostParams, distance_km, grade_quantities, transport_per_kg
from .jsmath import to_fixed
from .validator import validate


def paise(rupees: float) -> int:
    from decimal import ROUND_HALF_UP, Decimal
    return int((Decimal(str(rupees)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def build_problem(lot: dict, buyers: list[dict], baseline_price: float, costs: CostParams = COSTS, *,
                  vehicle_capacity_kg: float = 1000, truck_fixed_cost: float = 0, quotes: list[dict] | None = None,
                  km_of=None, load_hours: float = 1.0, mandi_hours: float = 2.0, loss_bp_per_hour: int = 0,
                  time_limit_s: float = 10.0, allow_estimates: bool = True) -> tuple[cpsat.Problem, dict]:
    supply = ({g: int(lot["supply"].get(g, 0)) for g in cpsat.GRADES} if lot.get("supply") else
              {g: int(v) for g, v in grade_quantities(lot["qtyKg"], lot["gradeSplit"]).items()})
    offers, vehicles, meta = [], [], {}
    quoted_stops: set[str] = set()
    for q in quotes or []:
        vehicles.append(cpsat.Vehicle(
            id=q["id"], stops=tuple(q["stops"]), hours_to_stop=tuple(q["hoursToStop"]), capacity_kg=int(q["capacityKg"]),
            trip_cost_paise=int(q["tripCostPaise"]), max_trips=int(q.get("maxTrips", 1)), expires_h=q.get("expiresH"),
            quoted=True, transporter_id=q.get("transporterId"), km_to_stop=tuple(q.get("kmToStop", ()))))
        quoted_stops.update(q["stops"])
    for b in buyers:
        km = km_of(b) if km_of else distance_km(lot["location"], b["location"], costs)
        hours = km / costs.avgSpeedKmh
        excluded = "Cancelled by buyer" if b.get("status") == "cancelled" else b.get("excluded")
        if not excluded and not allow_estimates and str(b["id"]) not in quoted_stops:
            excluded = "No transport quote for this buyer (FPO requires quoted transport)"
        o = cpsat.Offer(
            id=str(b["id"]), buyer_id=str(b.get("buyerId", b["id"])), name=b["name"],
            price_paise={g: paise(p) for g, p in (b.get("prices") or {}).items() if p is not None},
            max_kg=int(math.floor(b["capacityKg"])), min_kg=int(b.get("minKg") or 0),
            reliability_bp=int(b.get("reliabilityBp", cpsat.BP)), receive_hours=float(b.get("receiveHours", 0)),
            window_start_h=b.get("windowStartH"), window_end_h=b.get("windowEndH"), expires_h=b.get("expiresH"),
            loss_bp_per_hour=int(b.get("lossBpPerHour", loss_bp_per_hour)), excluded=excluded,
            buyer_type=b.get("type", "retail"))
        offers.append(o)
        meta[o.id] = {"buyer": b, "km": km, "hours": hours}
        if o.id not in quoted_stops and allow_estimates:  # no real quote for this buyer: a labelled per-kg estimate
            cap = int(vehicle_capacity_kg)
            vehicles.append(cpsat.Vehicle(
                id=f"est:{o.id}", stops=(o.id,), hours_to_stop=(hours,), capacity_kg=cap,
                trip_cost_paise=paise(truck_fixed_cost), per_kg_paise=paise(transport_per_kg(km, costs)),
                max_trips=max(1, math.ceil(o.max_kg / cap)), quoted=False, km_to_stop=(km,)))
    p = cpsat.Problem(supply=supply, offers=tuple(offers), vehicles=tuple(vehicles),
                      mandi_paise_per_kg=paise(baseline_price), hours_left=float(lot["hoursLeft"]),
                      load_hours=load_hours, handling_paise_per_kg=paise(costs.handlingPerKg),
                      mandi_hours=mandi_hours, time_limit_s=time_limit_s)
    return p, meta


def solve_cpsat(lot: dict, buyers: list[dict], baseline_price: float, costs: CostParams = COSTS, **kw) -> dict:
    """Same result shape as the greedy engine (lines, rejected, totals) plus mandi fallback, paise totals,
    validation and solver statistics."""
    p, meta = build_problem(lot, buyers, baseline_price, costs, **kw)
    sol = cpsat.solve(p)
    check = validate(p, sol) if sol.status in ("OPTIMAL", "FEASIBLE") else None
    tot = cpsat.contracted_totals(p, sol) if check else None
    vehicles = {v.id: v for v in p.vehicles}

    rejected = []
    for o in p.offers:
        b = meta[o.id]["buyer"]
        if o.excluded:
            rejected.append({"buyer": b, "reason": o.excluded})
            continue
        reasons = [cpsat.timing_reason(p, o, v) for v in p.vehicles if o.id in v.stops]
        if reasons and all(r is not None for r in reasons):
            rejected.append({"buyer": b, "reason": reasons[0]})

    lines = []
    for oid, ln in (tot["lines"].items() if tot else []):
        b, m = meta[oid]["buyer"], meta[oid]
        vs = [vehicles[v] for v in ln["vehicles"]]
        hours = max((cpsat.stop_hours(v, oid) or 0) for v in vs)
        items = [{"grade": g, "kg": it["kg"], "price": it["pricePaise"] / 100, "gross": it["grossPaise"] / 100,
                  "transport": it["transportPaise"] / 100, "handling": it["handlingPaise"] / 100,
                  "grossPaise": it["grossPaise"], "transportPaise": it["transportPaise"], "handlingPaise": it["handlingPaise"]}
                 for g, it in sorted(ln["items"].items())]
        trips = sum(sol.trips.get(v.id, 0) for v in vs)
        fixed = sum(sol.trips.get(v.id, 0) * v.trip_cost_paise for v in vs if v.stops == (oid,))
        lines.append({
            "buyer": b, "km": m["km"], "travelH": to_fixed(hours + float(b.get("receiveHours", 0)), 1), "items": items,
            "kg": ln["kg"], "gross": ln["grossPaise"] / 100, "costs": (ln["handlingPaise"] + ln["transportPaise"]) / 100,
            "net": ln["netPaise"] / 100, "netPaise": ln["netPaise"], "trucks": trips, "truckCost": fixed / 100,
            "transportBasis": "quoted" if all(v.quoted for v in vs) else "estimate", "vehicles": ln["vehicles"],
            "reliabilityBp": next(o.reliability_bp for o in p.offers if o.id == oid)})
    lines.sort(key=lambda x: -x["netPaise"])

    net = tot["netPaise"] if tot else 0
    base = sum(p.supply.values()) * p.mandi_paise_per_kg
    basis = {x["transportBasis"] for x in lines}
    return {
        "solver": "cpsat", "feasible": bool(lines) and bool(check and check.ok),
        "supply": p.supply, "lines": lines, "rejected": rejected,
        "unallocated": tot["unsoldKg"] if tot else sum(p.supply.values()),
        "mandiKg": tot["mandiKg"] if tot else 0, "mandiValue": (tot["mandiValuePaise"] / 100) if tot else 0,
        "gross": sum(x["gross"] for x in lines) + ((tot["mandiValuePaise"] / 100) if tot else 0),
        "costs": sum(x["costs"] for x in lines), "net": net / 100, "netPaise": net,
        "expectedNetPaise": check.expected_net_paise if check else None,
        "baseline": base / 100, "baselinePaise": base, "extra": (net - base) / 100,
        "upliftPct": round((net - base) / base * 100) if base else 0,
        "transportBasis": (basis.pop() if len(basis) == 1 else "mixed") if basis else None,
        "validation": check.as_dict() if check else {"ok": False, "violations": [f"solver status {sol.status}"]},
        "solverStats": {"status": sol.status, "wallSeconds": sol.wall_s, "objectivePaise": sol.objective_paise,
                        "bestBoundPaise": sol.best_bound_paise, "gapPaise": sol.best_bound_paise - sol.objective_paise,
                        "trips": sol.trips, "variables": len(sol.allocations)},
    }
