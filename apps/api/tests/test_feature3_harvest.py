"""Feature 3: smart harvest calendar. Deterministic day scoring over stored records only."""
import datetime as dt

import pytest
from beanie import PydanticObjectId

from app.models import HarvestPlan, MandiPrice
from app.services.harvest import day_range, recommend, score_days, spread, trend

from .conftest import needs_mongo
from .flows import phone
from .helpers import Api, staff_login

D = dt.date


def test_spread_adds_up_exactly_and_covers_the_window():
    s = spread(1000, "2026-12-01", "2026-12-03")
    assert sum(s.values()) == 1000 and list(s.values()) == [334, 333, 333]
    assert len(day_range("2026-12-30", "2027-01-02")) == 4


def test_trend_is_a_direction_from_stored_points_only():
    assert trend([(D(2026, 12, 1), 1000)])["direction"] == "unknown"
    up = trend([(D(2026, 12, 1), 1000), (D(2026, 12, 4), 1100), (D(2026, 12, 7), 1200)])
    assert up["direction"] == "rising" and up["pctPerWeek"] > 2 and "not a forecast" in up["reason"]
    assert trend([(D(2026, 12, 1), 1000), (D(2026, 12, 2), 1001), (D(2026, 12, 3), 1000)])["direction"] == "steady"
    assert "predicted" not in str(up).lower()


def test_recommendation_picks_lowest_pressure_then_earliest_and_explains():
    days = day_range("2026-12-01", "2026-12-04")
    rows = score_days(days, others={days[0]: 900, days[1]: 100, days[2]: 100}, stuck={days[0]: 200},
                      demand={days[2]: 50})
    assert [r["pressureKg"] for r in rows] == [1100, 100, 50, 0]
    rec = recommend(rows)
    assert rec["date"] == "2026-12-04"
    assert any("demand unknown, not zero" in w for w in rec["why"])
    assert any("Busiest day" in w and "2026-12-01" in w for w in rec["why"])
    assert recommend(score_days(days, {}, {}, {}))["date"] == "2026-12-01"  # all equal → earliest
    assert recommend([]) is None


@pytest.fixture
def api():
    return Api()


@needs_mongo
async def test_harvest_plans_advice_privacy_and_fpo_calendar(db, api):
    today = dt.date.today()
    w0, w1 = (today + dt.timedelta(days=2)).isoformat(), (today + dt.timedelta(days=6)).isoformat()
    async with api.client() as a, api.client() as b, api.client() as staff, api.client() as buyer:
        fpo = (await a.get("/api/v1/fpos")).json()[0]
        await api.farmer(a, phone(), fpo["id"])
        await api.farmer(b, phone(), fpo["id"])
        # neighbour b plans a big harvest early in the window
        r = await b.post("/api/v1/farm/harvests", json={"crop": "Tomato", "expectedQtyKg": 6000, "windowStart": w0,
                                                        "windowEnd": (today + dt.timedelta(days=3)).isoformat()})
        assert r.status_code == 201, r.text
        body = {"crop": "Tomato", "expectedQtyKg": 2000, "windowStart": w0, "windowEnd": w1, "clientId": "harv-0001"}
        r = await a.post("/api/v1/farm/harvests", json=body)
        assert r.status_code == 201, r.text
        h = r.json()
        assert h["isEstimate"] and (await a.post("/api/v1/farm/harvests", json=body)).json()["id"] == h["id"]
        adv = h["advice"]
        assert adv["otherPlans"] == 1 and len(adv["days"]) == 5
        assert adv["days"][0]["othersPlannedKg"] == 3000 and adv["days"][2]["othersPlannedKg"] == 0
        assert adv["recommended"]["date"] not in (w0, (today + dt.timedelta(days=3)).isoformat())
        assert adv["sellBy"]["shadeHours"] > adv["sellBy"]["sunHours"]
        assert "Nothing here is a booking or a price forecast" in adv["basis"]
        # the neighbour's identity never appears
        assert "Test Farmer" not in str(adv) and "farmerId" not in str(adv)
        # mandi trend from stored prices only
        assert adv["mandiTrend"]["market"] and adv["mandiTrend"]["direction"] in ("rising", "falling", "steady", "unknown")
        n_prices = await MandiPrice.find({"meta.commodity": "Tomato"}).count()
        assert adv["mandiTrend"]["points"] <= n_prices
        # validation
        for bad in ({**body, "clientId": None, "windowEnd": (today - dt.timedelta(days=1)).isoformat(), "windowStart": (today - dt.timedelta(days=3)).isoformat()},
                    {**body, "clientId": None, "windowStart": w1, "windowEnd": w0},
                    {**body, "clientId": None, "windowEnd": (today + dt.timedelta(days=60)).isoformat()},
                    {**body, "clientId": None, "expectedQtyKg": 0}):
            assert (await a.post("/api/v1/farm/harvests", json=bad)).status_code == 422, bad
        # mark harvested → leaves the active list; other farmers cannot touch it
        assert (await b.patch(f"/api/v1/farm/harvests/{h['id']}", json={"status": "cancelled"})).status_code == 404
        r = await a.patch(f"/api/v1/farm/harvests/{h['id']}", json={"status": "harvested"})
        assert r.json()["status"] == "harvested" and r.json()["harvestedOn"] == today.isoformat()
        assert (await a.get("/api/v1/farm/harvests")).json() == []
        assert len((await a.get("/api/v1/farm/harvests?include=all")).json()) == 1
        # FPO calendar: aggregate per day, FPO-scoped, staff only
        await staff_login(api, staff, phone("+91973"), PydanticObjectId(fpo["id"]), role="fpo_staff")
        cal = (await staff.get(f"/api/v1/fpo/harvest-calendar?from={w0}&to={w1}")).json()
        tom = next(c for c in cal["crops"] if c["crop"] == "Tomato")
        assert tom["plannedKg"] == 6000 and tom["peakDay"] == w0  # a's plan is harvested, not planned
        assert (await staff.get(f"/api/v1/fpo/harvest-calendar?from={w1}&to={w0}")).status_code == 422
        await api.login(buyer, phone("+91974"))
        assert (await buyer.get(f"/api/v1/fpo/harvest-calendar?from={w0}&to={w1}")).status_code == 403
        assert (await a.get(f"/api/v1/fpo/harvest-calendar?from={w0}&to={w1}")).status_code == 403
        assert await HarvestPlan.count() == 2
