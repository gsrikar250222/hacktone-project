from .greedy import (
    COSTS,
    CostParams,
    build_rescue_plan,
    distance_km,
    grade_quantities,
    replan_after_cancel,
    spoilage_hours,
    transport_per_kg,
)
from .milp import TruckParams, build_rescue_plan_milp


def solve(lot, buyers, baseline_price=3, costs=COSTS, solver="greedy", trucks=None, km_of=None, **cpsat_kw):
    """solver: 'cpsat' (the API default: integer kg/paise, mandi fallback, validated), 'ortools' (LP/MILP) or
    'greedy' (kept for the web demo's JS parity and to explain plans; not optimal)."""
    if solver == "cpsat":
        from .adapter import solve_cpsat
        t = trucks or TruckParams()
        return solve_cpsat(lot, buyers, baseline_price, costs, vehicle_capacity_kg=t.vehicleCapacityKg,
                           truck_fixed_cost=t.truckFixedCost, km_of=km_of, **cpsat_kw)
    if solver == "ortools":
        return build_rescue_plan_milp(lot, buyers, baseline_price, costs, trucks or TruckParams(), km_of)
    plan = build_rescue_plan(lot, buyers, baseline_price, costs, km_of)
    plan["solver"] = "greedy"
    return plan


__all__ = [
    "COSTS", "CostParams", "TruckParams", "build_rescue_plan", "build_rescue_plan_milp", "distance_km",
    "grade_quantities", "replan_after_cancel", "solve", "spoilage_hours", "transport_per_kg",
]
