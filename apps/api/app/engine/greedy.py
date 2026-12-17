"""DARE — Dynamic Agricultural Recovery Engine (Python port of apps/api/tests/fixtures/js_engine/engine.js).

Inputs and outputs are identical to the JS engine (same keys, same rounding), so the
web demo, the API and the tests all agree on every rupee.

    lot    = {crop, qtyKg, gradeSplit: {A,B,C}, location: {lat,lng}, hoursLeft}
    buyers = [{id, name, type, location: {lat,lng}, prices: {A?,B?,C?}, capacityKg, receiveHours, status}]

Method: score every (grade → buyer) pair by net ₹/kg, filter by spoilage deadline,
then fill the best pairs first (greedy).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from .jsmath import js_round, to_fixed

GRADES = ("A", "B", "C")


@dataclass(frozen=True)
class CostParams:
    handlingPerKg: float = 0.5  # ₹/kg loading, crates, sorting
    transportBase: float = 0.4  # ₹/kg fixed part
    transportPerKm: float = 0.012  # ₹/kg per km
    avgSpeedKmh: float = 35  # truck speed on AP roads
    roadFactor: float = 1.3  # straight line → road distance (until OSRM/ORS routing)

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


COSTS = CostParams()
_R = 6371


def distance_km(a: dict, b: dict, costs: CostParams = COSTS) -> int:
    """Haversine × road factor, rounded to whole km (Math.round)."""
    to_rad = math.pi / 180
    d_lat = (b["lat"] - a["lat"]) * to_rad
    d_lng = (b["lng"] - a["lng"]) * to_rad
    h = math.sin(d_lat / 2) ** 2 + math.cos(a["lat"] * to_rad) * math.cos(b["lat"] * to_rad) * math.sin(d_lng / 2) ** 2
    return js_round(2 * _R * math.asin(math.sqrt(h)) * costs.roadFactor)


def transport_per_kg(km: float, costs: CostParams = COSTS) -> float:
    return to_fixed(costs.transportBase + costs.transportPerKm * km, 2)


def grade_quantities(qty_kg: float, grade_split: dict) -> dict[str, float]:
    a = js_round(qty_kg * grade_split.get("A", 0) / 100)
    b = js_round(qty_kg * grade_split.get("B", 0) / 100)
    return {"A": a, "B": b, "C": qty_kg - a - b}


def _num(x: float) -> float | int:
    """Render integral floats as ints, like JSON.stringify does for JS numbers."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def score_pairs(lot: dict, buyers: list[dict], baseline_price: float, costs: CostParams, km_of=None):
    """Feasibility filter + net ₹/kg scoring. Shared by the greedy and the MILP solver."""
    capacity: dict[Any, float] = {}
    rejected: list[dict] = []
    pairs: list[dict] = []
    meta: dict[Any, dict] = {}
    for b in buyers:
        km = km_of(b) if km_of else distance_km(lot["location"], b["location"], costs)
        travel_h = to_fixed(km / costs.avgSpeedKmh + b["receiveHours"], 1)
        if b.get("status") == "cancelled":
            rejected.append({"buyer": b, "reason": "Cancelled by buyer"})
            continue
        if travel_h > lot["hoursLeft"]:
            rejected.append(
                {"buyer": b, "reason": f"Needs {_num(travel_h)}h — only {_num(lot['hoursLeft'])}h before spoilage"}
            )
            continue
        capacity[b["id"]] = b["capacityKg"]
        tpk = transport_per_kg(km, costs)
        meta[b["id"]] = {"buyer": b, "km": km, "travelH": travel_h, "transportPerKg": tpk}
        for g in GRADES:
            price = (b.get("prices") or {}).get(g)
            if price is None:
                continue
            net = to_fixed(price - tpk - costs.handlingPerKg, 2)
            if net <= baseline_price - 0.01 and b.get("type") != "mandi":
                continue  # not worth it vs the local mandi
            pairs.append(
                {"buyer": b, "grade": g, "price": price, "km": km, "travelH": travel_h,
                 "transportPerKg": tpk, "netPerKg": net}
            )
    # Best net ₹/kg first; prefer faster buyers on ties (fresher = safer). Stable, like V8's sort.
    pairs.sort(key=lambda p: (-p["netPerKg"], p["travelH"]))
    return pairs, capacity, rejected, meta


def make_item(grade: str, kg: float, price: float, tpk: float, costs: CostParams) -> dict:
    return {
        "grade": grade, "kg": kg, "price": price,
        "gross": kg * price,
        "transport": js_round(kg * tpk),
        "handling": js_round(kg * costs.handlingPerKg),
    }


def summarise(lot: dict, supply: dict, lines_by_buyer: dict, rejected: list, left: dict,
              baseline_price: float) -> dict:
    lines = []
    for line in lines_by_buyer.values():
        kg = sum(i["kg"] for i in line["items"])
        gross = sum(i["gross"] for i in line["items"])
        line_costs = sum(i["transport"] + i["handling"] for i in line["items"])
        lines.append({**line, "kg": kg, "gross": js_round(gross), "costs": line_costs,
                      "net": js_round(gross - line_costs)})
    lines.sort(key=lambda ln: -ln["net"])

    unallocated = left["A"] + left["B"] + left["C"]
    gross = sum(ln["gross"] for ln in lines)
    total_costs = sum(ln["costs"] for ln in lines)
    net = gross - total_costs
    baseline = js_round(lot["qtyKg"] * baseline_price)
    return {
        "feasible": len(lines) > 0,
        "supply": supply, "lines": lines, "rejected": rejected, "unallocated": unallocated,
        "gross": gross, "costs": total_costs, "net": net, "baseline": baseline,
        "extra": net - baseline,
        "upliftPct": js_round((net - baseline) / baseline * 100) if baseline else 0,
    }


def build_rescue_plan(lot: dict, buyers: list[dict], baseline_price: float = 3,
                      costs: CostParams = COSTS, km_of=None) -> dict:
    supply = dict(lot["supply"]) if lot.get("supply") else grade_quantities(lot["qtyKg"], lot["gradeSplit"])
    pairs, capacity, rejected, _ = score_pairs(lot, buyers, baseline_price, costs, km_of)

    left = dict(supply)
    lines_by_buyer: dict[Any, dict] = {}
    for p in pairs:
        bid = p["buyer"]["id"]
        take = min(left[p["grade"]], capacity[bid])
        if take <= 0:
            continue
        left[p["grade"]] -= take
        capacity[bid] -= take
        if bid not in lines_by_buyer:
            lines_by_buyer[bid] = {"buyer": p["buyer"], "km": p["km"], "travelH": p["travelH"], "items": []}
        lines_by_buyer[bid]["items"].append(make_item(p["grade"], take, p["price"], p["transportPerKg"], costs))

    return summarise(lot, supply, lines_by_buyer, rejected, left, baseline_price)


def replan_after_cancel(lot: dict, buyers: list[dict], cancelled_id: Any, baseline_price: float = 3,
                        costs: CostParams = COSTS) -> dict:
    updated = [{**b, "status": "cancelled"} if b["id"] == cancelled_id else b for b in buyers]
    return {"buyers": updated, "plan": build_rescue_plan(lot, updated, baseline_price, costs)}


def spoilage_hours(ripeness: str = "ripe", shade: bool = True, temp_c: float = 32) -> int:
    base = {"green": 168, "turning": 96, "ripe": 48, "overripe": 18}.get(ripeness, 48)
    heat = 0.75 if temp_c > 30 else 1
    return js_round(base * heat * (1 if shade else 0.7))
