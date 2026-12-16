"""Multi-lot buyer cart: allocate a buyer's total capacity across the lots in its cart.

Problem (a single-constraint linear program):

    maximise   Σ w_i · x_i
    subject to Σ x_i ≤ C            (the buyer's total truck / storage capacity, when given)
               0 ≤ x_i ≤ maxKg_i    (what the buyer is willing to take from lot i, never above the lot's kg)

With one capacity constraint the LP optimum is to fill items in descending w_i (fractional knapsack; an
exchange argument shows any other allocation can be improved). The weight is explicit and favours rescue:
lots that spoil soonest first, then the nearest, then the lot number, so the order is deterministic and can be
shown to the buyer line by line. Whole kg only.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CartLine:
    case_id: str
    case_no: str
    max_kg: int
    hours_left: float | None
    distance_km: float


def priority(line: CartLine) -> tuple:
    hours = line.hours_left if line.hours_left is not None else float("inf")
    return (hours, line.distance_km, line.case_no)


def allocate(lines: list[CartLine], capacity_kg: int | None) -> list[dict]:
    """Return one row per line, in priority order: allocatedKg and the reason for any shortfall."""
    remaining = capacity_kg if capacity_kg is not None else sum(ln.max_kg for ln in lines)
    out = []
    for rank, ln in enumerate(sorted(lines, key=priority), start=1):
        take = max(0, min(ln.max_kg, remaining))
        remaining -= take
        reason = None
        if take < ln.max_kg:
            reason = "Your total capacity is used up by more urgent lots" if take == 0 else \
                "Partly filled: your total capacity ran out"
        out.append({"caseId": ln.case_id, "caseNo": ln.case_no, "rank": rank, "requestedKg": ln.max_kg,
                    "allocatedKg": take, "hoursLeft": ln.hours_left, "distanceKm": ln.distance_km, "reason": reason})
    return out


def max_spend_paise(prices: dict[str, float | None], grade_pct: dict[str, float] | None, kg: int) -> int:
    """Upper bound of what the buyer would pay for `kg` at its own prices, using the lot's grade split.
    Grades the buyer did not price contribute nothing. An estimate, not an order."""
    if kg <= 0:
        return 0
    pct = grade_pct or {"A": 0, "B": 0, "C": 100}
    from decimal import ROUND_HALF_UP, Decimal
    total = Decimal(0)
    for g in ("A", "B", "C"):
        p = prices.get(g)
        if p is None:
            continue
        total += Decimal(str(p)) * 100 * Decimal(kg) * Decimal(str(pct.get(g, 0))) / 100
    return int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
