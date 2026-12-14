"""OR-Tools MILP mode for the DARE engine.

Same inputs/outputs as the greedy engine, plus truck economics the greedy cannot see:
  • each buyer delivery needs whole trucks of `vehicleCapacityKg`
  • each truck trip costs `truckFixedCost` ₹ on top of the per-kg transport rate

Maximise  Σ net₍g,b₎·x₍g,b₎ − truckFixedCost·Σ trucks₍b₎
s.t.      Σ_b x₍g,b₎ ≤ supply₍g₎            (grade supply)
          Σ_g x₍g,b₎ ≤ capacity₍b₎          (buyer offer capacity)
          Σ_g x₍g,b₎ ≤ vehicleCap·trucks₍b₎  (vehicle capacity)
          x integer kg ≥ 0, trucks integer ≥ 0

The greedy plan is always computed too and kept as a fallback: if OR-Tools is missing,
times out, or finds nothing better, the greedy plan is returned (solver = "greedy").
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .greedy import COSTS, CostParams, build_rescue_plan, grade_quantities, make_item, score_pairs, summarise


@dataclass(frozen=True)
class TruckParams:
    vehicleCapacityKg: float = 1000
    truckFixedCost: float = 0  # ₹ per truck trip (driver bata, tolls, loading crew)
    timeLimitMs: int = 2000


def _apply_truck_costs(plan: dict, trucks: TruckParams) -> dict:
    """Add truck counts/costs to each line and recompute totals (no-op when fixed cost is 0)."""
    for ln in plan["lines"]:
        n = math.ceil(ln["kg"] / trucks.vehicleCapacityKg) if ln["kg"] > 0 else 0
        ln["trucks"] = n
        ln["truckCost"] = n * trucks.truckFixedCost
        if ln["truckCost"]:
            ln["costs"] += ln["truckCost"]
            ln["net"] -= ln["truckCost"]
    if trucks.truckFixedCost:
        plan["lines"].sort(key=lambda ln: -ln["net"])
        plan["costs"] = sum(ln["costs"] for ln in plan["lines"])
        plan["net"] = plan["gross"] - plan["costs"]
        plan["extra"] = plan["net"] - plan["baseline"]
        b = plan["baseline"]
        plan["upliftPct"] = math.floor((plan["net"] - b) / b * 100 + 0.5) if b else 0
    return plan


def build_rescue_plan_milp(lot: dict, buyers: list[dict], baseline_price: float = 3,
                           costs: CostParams = COSTS, trucks: TruckParams = TruckParams(),
                           km_of=None) -> dict:
    greedy = _apply_truck_costs(build_rescue_plan(lot, buyers, baseline_price, costs, km_of), trucks)
    greedy["solver"] = "greedy"
    try:
        from ortools.linear_solver import pywraplp
    except ImportError:  # pragma: no cover
        return greedy

    supply = dict(lot["supply"]) if lot.get("supply") else grade_quantities(lot["qtyKg"], lot["gradeSplit"])
    pairs, capacity, rejected, meta = score_pairs(lot, buyers, baseline_price, costs, km_of)
    if not pairs:
        return greedy

    solver = pywraplp.Solver.CreateSolver("SCIP") or pywraplp.Solver.CreateSolver("CBC")
    if solver is None:  # pragma: no cover
        return greedy
    solver.SetTimeLimit(trucks.timeLimitMs)

    x = [solver.IntVar(0, supply[p["grade"]], f"x{i}") for i, p in enumerate(pairs)]
    max_trucks = {bid: math.ceil(cap / trucks.vehicleCapacityKg) for bid, cap in capacity.items()}
    n = {bid: solver.IntVar(0, max_trucks[bid], f"n_{bid}") for bid in capacity}

    for g in ("A", "B", "C"):
        idx = [i for i, p in enumerate(pairs) if p["grade"] == g]
        if idx:
            solver.Add(sum(x[i] for i in idx) <= supply[g])
    for bid, cap in capacity.items():
        idx = [i for i, p in enumerate(pairs) if p["buyer"]["id"] == bid]
        if idx:
            load = sum(x[i] for i in idx)
            solver.Add(load <= cap)
            solver.Add(load <= trucks.vehicleCapacityKg * n[bid])

    solver.Maximize(
        sum(p["netPerKg"] * x[i] for i, p in enumerate(pairs))
        - trucks.truckFixedCost * sum(n.values())
    )
    status = solver.Solve()
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return greedy

    left = dict(supply)
    lines_by_buyer: dict[Any, dict] = {}
    for i, p in enumerate(pairs):  # pairs are already sorted best-first, so items keep that order
        kg = round(x[i].solution_value())
        if kg <= 0:
            continue
        bid = p["buyer"]["id"]
        left[p["grade"]] -= kg
        if bid not in lines_by_buyer:
            m = meta[bid]
            lines_by_buyer[bid] = {"buyer": m["buyer"], "km": m["km"], "travelH": m["travelH"], "items": []}
        lines_by_buyer[bid]["items"].append(make_item(p["grade"], kg, p["price"], p["transportPerKg"], costs))

    plan = _apply_truck_costs(summarise(lot, supply, lines_by_buyer, rejected, left, baseline_price), trucks)
    plan["solver"] = "ortools"
    return plan if plan["net"] > greedy["net"] else greedy
