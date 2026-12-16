"""Smart harvest calendar.

For a farmer's planned harvest window, score every day by how crowded the FPO's market is likely to be:

    pressure(d) = kg other members plan to harvest on d   (their own estimates, spread evenly over their window)
                + kg of this crop already stuck in open rescue lots that are still sellable on d
                − kg real buyers have open offers for on d (offers whose validity covers d)

The suggested day is the one with the lowest pressure (earliest on a tie). Every input is a stored record:
no price or demand is forecast. Days without any open offer show "no known demand", not zero demand.
The mandi trend is a least-squares slope over stored prices only, reported as a direction, never as a price.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from ..engine import spoilage_hours
from ..models import BuyerOffer, Fpo, HarvestPlan, MandiPrice, OrgBuyerLink, RescueCase
from .prices import price_series

MAX_WINDOW_DAYS = 31
OPEN_CASE = ("searching", "plan_ready", "no_feasible_plan", "accepted")


def day_range(start: str, end: str) -> list[date]:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return [a + timedelta(days=i) for i in range((b - a).days + 1)]


def spread(qty: int, start: str, end: str) -> dict[date, int]:
    """Spread a planned quantity evenly over its window (whole kg, parts add up exactly)."""
    days = day_range(start, end)
    base, rest = divmod(int(qty), len(days))
    return {d: base + (1 if i < rest else 0) for i, d in enumerate(days)}


def trend(points: list[tuple[date, float]]) -> dict:
    """Least-squares slope of modal price (₹/quintal) per day over stored records; direction only."""
    if len(points) < 3:
        return {"direction": "unknown", "points": len(points), "reason": "Fewer than 3 stored prices"}
    x0 = points[0][0]
    xs = [(d - x0).days for d, _ in points]
    ys = [p for _, p in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return {"direction": "unknown", "points": n, "reason": "All prices on one day"}
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
    pct_week = slope * 7 / my * 100 if my else 0
    direction = "rising" if pct_week > 2 else "falling" if pct_week < -2 else "steady"
    return {"direction": direction, "points": n, "pctPerWeek": round(pct_week, 1),
            "firstModalPerQuintal": ys[0], "lastModalPerQuintal": ys[-1],
            "from": points[0][0].isoformat(), "to": points[-1][0].isoformat(),
            "reason": "Least-squares slope of stored mandi modal prices; not a forecast"}


def score_days(days: list[date], others: dict[date, int], stuck: dict[date, int],
               demand: dict[date, int]) -> list[dict]:
    rows = []
    for d in days:
        o, s, k = others.get(d, 0), stuck.get(d, 0), demand.get(d, 0)
        rows.append({"date": d.isoformat(), "othersPlannedKg": o, "stuckLotsKg": s, "knownDemandKg": k,
                     "pressureKg": o + s - k, "demandKnown": k > 0})
    return rows


def recommend(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    best = min(rows, key=lambda r: (r["pressureKg"], r["date"]))
    worst = max(rows, key=lambda r: (r["pressureKg"], r["date"]))
    why = [f"Other members plan {best['othersPlannedKg']:,} kg that day"]
    if best["stuckLotsKg"]:
        why.append(f"{best['stuckLotsKg']:,} kg of this crop is already waiting for buyers")
    why.append(f"Buyers have open offers for {best['knownDemandKg']:,} kg" if best["demandKnown"]
               else "No buyer has an open offer for that day yet (demand unknown, not zero)")
    if worst["date"] != best["date"] and worst["pressureKg"] > best["pressureKg"]:
        why.append(f"Busiest day in your window is {worst['date']} ({worst['pressureKg']:,} kg pressure)")
    return {"date": best["date"], "pressureKg": best["pressureKg"], "why": why}


def _day_bounds(d: date) -> tuple[datetime, datetime]:
    return datetime.combine(d, time.min, UTC), datetime.combine(d, time.max, UTC)


async def advice(plan: HarvestPlan) -> dict:
    days = day_range(plan.windowStart, plan.windowEnd)
    lo, hi = _day_bounds(days[0])[0], _day_bounds(days[-1])[1]
    others: dict[date, int] = {}
    stuck: dict[date, int] = {}
    demand: dict[date, int] = {}
    n_others = 0
    if plan.fpoId:
        async for o in HarvestPlan.find({"fpoId": plan.fpoId, "crop": plan.crop, "status": "planned",
                                         "_id": {"$ne": plan.id}, "windowStart": {"$lte": plan.windowEnd},
                                         "windowEnd": {"$gte": plan.windowStart}}):
            n_others += 1
            for d, kg in spread(o.expectedQtyKg, o.windowStart, o.windowEnd).items():
                if days[0] <= d <= days[-1]:
                    others[d] = others.get(d, 0) + kg
        async for c in RescueCase.find({"fpoId": plan.fpoId, "crop": plan.crop, "status": {"$in": list(OPEN_CASE)},
                                        "spoilageDeadline": {"$gte": lo}}):
            dl = c.spoilageDeadline.date()
            for d in days:
                if d <= dl:
                    stuck[d] = stuck.get(d, 0) + int(c.qtyWeighedKg or c.qtyKg)
        verified = [lk.buyerId for lk in await OrgBuyerLink.find(OrgBuyerLink.fpoId == plan.fpoId,
                                                                  OrgBuyerLink.status == "verified").to_list()]
        async for off in BuyerOffer.find({"buyerId": {"$in": verified}, "crop": plan.crop, "status": "open",
                                          "validUntil": {"$gte": lo}, "validFrom": {"$lte": hi}}):
            vf = off.validFrom if off.validFrom.tzinfo else off.validFrom.replace(tzinfo=UTC)
            vu = off.validUntil if off.validUntil.tzinfo else off.validUntil.replace(tzinfo=UTC)
            for d in days:
                s, e = _day_bounds(d)
                if vf <= e and vu >= s:
                    demand[d] = demand.get(d, 0) + int(off.remainingKg)
    rows = score_days(days, others, stuck, demand)
    fpo = await Fpo.get(plan.fpoId) if plan.fpoId else None
    market = fpo.settings.baselineMarket if fpo else None
    series: list[MandiPrice] = await price_series(plan.crop, market, 14) if market else []
    shelf_shade, shelf_sun = spoilage_hours("ripe", True, 32), spoilage_hours("ripe", False, 32)
    rec = recommend(rows)
    sell_by = None
    if rec:
        hd = date.fromisoformat(rec["date"])
        sell_by = {"inShade": (hd + timedelta(hours=shelf_shade)).isoformat(),
                   "inSun": (hd + timedelta(hours=shelf_sun)).isoformat(),
                   "shadeHours": shelf_shade, "sunHours": shelf_sun,
                   "rule": "Same ripe-produce shelf-life rule the app uses for SOS reports (32 °C)"}
    return {
        "planId": str(plan.id), "crop": plan.crop, "window": {"start": plan.windowStart, "end": plan.windowEnd},
        "expectedQtyKg": plan.expectedQtyKg, "days": rows, "recommended": rec, "sellBy": sell_by,
        "otherPlans": n_others, "mandiTrend": {"market": market, **trend([(p.date.date(), p.modalPrice) for p in series])},
        "basis": "Other members' plans are their own estimates. Demand counts only open offers from buyers your "
                 "FPO verified. Nothing here is a booking or a price forecast.",
    }


async def fpo_calendar(fpo_id, start: str, end: str, crop: str | None = None) -> dict:
    """FPO view: planned member harvests per day and crop (farmers' estimates), with stuck lots and real
    open demand alongside, so staff can see crowded days before they happen."""
    days = day_range(start, end)
    lo, hi = _day_bounds(days[0])[0], _day_bounds(days[-1])[1]
    flt = {"fpoId": fpo_id, "status": "planned", "windowStart": {"$lte": end}, "windowEnd": {"$gte": start}}
    if crop:
        flt["crop"] = crop
    per: dict[tuple[str, date], int] = {}
    plans = await HarvestPlan.find(flt).to_list()
    for p in plans:
        for d, kg in spread(p.expectedQtyKg, p.windowStart, p.windowEnd).items():
            if days[0] <= d <= days[-1]:
                per[(p.crop, d)] = per.get((p.crop, d), 0) + kg
    crops = sorted({p.crop for p in plans} | ({crop} if crop else set()))
    verified = [lk.buyerId for lk in await OrgBuyerLink.find(OrgBuyerLink.fpoId == fpo_id,
                                                              OrgBuyerLink.status == "verified").to_list()]
    demand: dict[tuple[str, date], int] = {}
    async for off in BuyerOffer.find({"buyerId": {"$in": verified}, "crop": {"$in": crops}, "status": "open",
                                      "validUntil": {"$gte": lo}, "validFrom": {"$lte": hi}}):
        vf = off.validFrom if off.validFrom.tzinfo else off.validFrom.replace(tzinfo=UTC)
        vu = off.validUntil if off.validUntil.tzinfo else off.validUntil.replace(tzinfo=UTC)
        for d in days:
            s, e = _day_bounds(d)
            if vf <= e and vu >= s:
                demand[(off.crop, d)] = demand.get((off.crop, d), 0) + int(off.remainingKg)
    out = []
    for c in crops:
        rows = [{"date": d.isoformat(), "plannedKg": per.get((c, d), 0), "knownDemandKg": demand.get((c, d), 0)}
                for d in days]
        peak = max(rows, key=lambda r: r["plannedKg"]) if rows else None
        out.append({"crop": c, "days": rows, "plannedKg": sum(r["plannedKg"] for r in rows),
                    "peakDay": peak["date"] if peak and peak["plannedKg"] else None})
    return {"from": start, "to": end, "crops": out, "plans": len(plans),
            "basis": "Planned kg are members' own estimates; demand is open offers from buyers this FPO verified."}
