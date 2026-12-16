"""Mandi prices: latest records + the baseline ₹/kg a farmer would net by dumping at the local mandi."""
from __future__ import annotations

from datetime import UTC, timedelta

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


async def store_prices(rows: list[dict], source: str = "agmarknet") -> int:
    """Insert rows not already stored (same state, market, commodity, variety and date). Returns inserted count."""
    from ..integrations.agmarknet import dedupe_key
    if not rows:
        return 0
    dates = sorted({r["date"] for r in rows})
    commodities = sorted({r["meta"]["commodity"] for r in rows})
    existing = await MandiPrice.find({"date": {"$gte": dates[0], "$lte": dates[-1]},
                                      "meta.commodity": {"$in": commodities}}).to_list()
    seen = {dedupe_key({"date": p.date if p.date.tzinfo else p.date.replace(tzinfo=UTC),
                        "meta": p.meta.model_dump()}) for p in existing}
    fresh: list[MandiPrice] = []
    for r in rows:
        k = dedupe_key(r)
        if k in seen:
            continue
        seen.add(k)
        fresh.append(MandiPrice(**r, source=source, ingestedAt=utcnow()))
    if fresh:
        await MandiPrice.insert_many(fresh)
    return len(fresh)


async def sync_agmarknet(client=None) -> dict:
    """Nightly job: pull today's AGMARKNET rows for the configured states x commodities."""
    from ..config import get_settings
    from ..integrations.agmarknet import describe, fetch
    s = get_settings()
    if not s.data_gov_api_key:
        raise RuntimeError("DATA_GOV_API_KEY is not set")
    report = {"fetched": 0, "inserted": 0, "errors": []}
    for state in s.agmarknet_states:
        for commodity in s.agmarknet_commodities:
            try:
                rows = await fetch(s.data_gov_api_key, s.agmarknet_resource_id, state, commodity, client,
                                   timeout=s.agmarknet_timeout_s, retries=s.agmarknet_retries)
            except Exception as e:  # one failing state must not stop the others
                report["errors"].append(f"{state}/{commodity}: {describe(e)}")
                continue
            report["fetched"] += len(rows)
            report["inserted"] += await store_prices(rows)
    return report
