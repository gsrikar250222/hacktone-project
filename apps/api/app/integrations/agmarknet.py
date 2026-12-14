"""AGMARKNET daily mandi prices from data.gov.in ("Current Daily Price of Various Commodities from Various
Markets (Mandi)"). Needs DATA_GOV_API_KEY (free key from data.gov.in, kept only in env vars).

Each record has: state, district, market, commodity, variety, grade, arrival_date (dd/mm/yyyy),
min_price, max_price, modal_price (₹/quintal). Rows that fail basic checks are skipped, never patched.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx

from .http import http

log = logging.getLogger("harvest.agmarknet")
BASE = "https://api.data.gov.in/resource"
PAGE = 1000


class PriceFeedError(RuntimeError):
    pass


def parse_record(r: dict) -> dict | None:
    """One API row → MandiPrice fields, or None when the row is unusable."""
    try:
        date = datetime.strptime(str(r["arrival_date"]).strip(), "%d/%m/%Y").replace(tzinfo=UTC)
        lo, hi, modal = float(r["min_price"]), float(r["max_price"]), float(r["modal_price"])
        meta = {"state": str(r["state"]).strip(), "district": str(r["district"]).strip(),
                "market": str(r["market"]).strip(), "commodity": str(r["commodity"]).strip(),
                "variety": (str(r.get("variety") or "").strip() or None)}
    except (KeyError, TypeError, ValueError):
        return None
    if modal <= 0 or lo < 0 or hi < lo or not (lo <= modal <= hi) or not meta["market"] or not meta["commodity"]:
        return None
    return {"date": date, "meta": meta, "minPrice": lo, "maxPrice": hi, "modalPrice": modal}


def dedupe_key(p: dict) -> tuple:
    m = p["meta"]
    return (m["state"].lower(), m["market"].lower(), m["commodity"].lower(), (m["variety"] or "").lower(),
            p["date"].date().isoformat())


async def fetch(api_key: str, resource_id: str, state: str, commodity: str,
                client: httpx.AsyncClient | None = None, max_pages: int = 20) -> list[dict]:
    """All usable rows for one state + commodity. Filters are also re-checked here, so a server that
    ignores a filter can never put another state's price into our data."""
    out: list[dict] = []
    async with http(client, timeout=30) as c:
        for page in range(max_pages):
            params = {"api-key": api_key, "format": "json", "limit": PAGE, "offset": page * PAGE,
                      "filters[state.keyword]": state, "filters[commodity]": commodity}
            r = await c.get(f"{BASE}/{resource_id}", params=params)
            if r.status_code != 200:
                raise PriceFeedError(f"data.gov.in {r.status_code}: {r.text[:200]}")
            body = r.json()
            rows = body.get("records") or []
            for row in rows:
                p = parse_record(row)
                if p and p["meta"]["state"].lower() == state.lower() \
                        and p["meta"]["commodity"].lower() == commodity.lower():
                    out.append(p)
            total = int(body.get("total") or 0)
            if len(rows) < PAGE or (page + 1) * PAGE >= total:
                break
    return out
