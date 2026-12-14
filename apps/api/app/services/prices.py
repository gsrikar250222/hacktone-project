"""Mandi prices: latest records + the baseline ₹/kg a farmer would net by dumping at the local mandi."""
from __future__ import annotations

from datetime import timedelta

from ..models import CostSettings, MandiPrice, utcnow


async def latest_price(commodity: str, market: str) -> MandiPrice | None:
    return await MandiPrice.find(
        MandiPrice.meta.commodity == commodity, MandiPrice.meta.market == market
    ).sort(-MandiPrice.date).first_or_none()


async def baseline_for(commodity: str, settings: CostSettings) -> tuple[float | None, dict | None]:
    """Baseline = latest modal price at the FPO's baseline market (₹/quintal → ₹/kg) − deduction.

    Returns (None, None) when there is no stored price: we never invent a baseline.
    """
    p = await latest_price(commodity, settings.baselineMarket)
    if p is None:
        return None, None
    per_kg = p.modalPrice / 100
    value = max(round(per_kg - settings.baselineDeductionPerKg, 2), 0)
    return value, {
        "mandiPriceId": str(p.id), "market": p.meta.market, "commodity": p.meta.commodity,
        "date": p.date.isoformat(), "modalPricePerQuintal": p.modalPrice, "source": p.source,
        "deductionPerKg": settings.baselineDeductionPerKg, "ingestedAt": p.ingestedAt.isoformat(),
    }


async def price_series(commodity: str, market: str | None, days: int) -> list[MandiPrice]:
    q = [MandiPrice.meta.commodity == commodity, MandiPrice.date >= utcnow() - timedelta(days=days)]
    if market:
        q.append(MandiPrice.meta.market == market)
    return await MandiPrice.find(*q).sort(+MandiPrice.date).to_list()
