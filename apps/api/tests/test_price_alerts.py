"""Price alerts: notify once per new price date that meets the target; per-user isolation and limits."""
from datetime import timedelta

import pytest

from app.models import MandiPrice, Notification, User, utcnow
from app.routers.price_alerts import check_price_alerts

from .conftest import needs_mongo
from .helpers import Api

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


async def _price(per_kg: float, hours_ago: float, market="Kolar"):
    await MandiPrice(date=utcnow() - timedelta(hours=hours_ago),
                     meta={"market": market, "district": "Kolar", "state": "Karnataka", "commodity": "Brinjal"},
                     minPrice=per_kg * 80, maxPrice=per_kg * 120, modalPrice=per_kg * 100).insert()


async def test_alert_fires_once_per_new_price_and_respects_target(db, api):
    async with api.client() as c, api.client() as other, api.client() as anon:
        await api.login(c, "+919844400001")
        await api.login(other, "+919844400002")
        me = await User.find_one(User.phone == "+919844400001")
        await _price(18, 30)
        r = await c.post("/api/v1/price-alerts", json={"commodity": "Brinjal", "targetPerKg": 20})
        assert r.status_code == 201, r.text
        a = r.json()
        assert a["currentPerKg"] == 18 and a["currentMarket"] == "Kolar" and a["lastNotifiedAt"] is None
        assert await check_price_alerts() == 0  # below target

        await _price(22, 5, market="Chintamani")
        assert await check_price_alerts() == 1
        n = await Notification.find(Notification.userId == me.id, Notification.type == "price.alert").to_list()
        assert len(n) == 1 and "₹22/kg" in n[0].title and "Chintamani" in n[0].body
        assert await check_price_alerts() == 0  # same price date: no repeat
        await _price(25, 1, market="Chintamani")
        assert await check_price_alerts() == 1  # a newer price meeting the target: tell again

        # market-specific alert already met → notified at creation
        r = await c.post("/api/v1/price-alerts", json={"commodity": "Brinjal", "market": "Chintamani", "targetPerKg": 21})
        assert r.json()["lastNotifiedPerKg"] == 25

        # isolation, auth, delete
        assert (await other.get("/api/v1/price-alerts")).json() == []
        assert (await other.delete(f"/api/v1/price-alerts/{a['id']}")).status_code == 404
        assert (await anon.get("/api/v1/price-alerts")).status_code == 401
        assert (await c.delete(f"/api/v1/price-alerts/{a['id']}")).status_code == 204
        assert len((await c.get("/api/v1/price-alerts")).json()) == 1


async def test_alert_limit_and_validation(db, api):
    async with api.client() as c:
        await api.login(c, "+919844400003")
        assert (await c.post("/api/v1/price-alerts", json={"commodity": "Brinjal", "targetPerKg": 0})).status_code == 422
        for i in range(10):
            assert (await c.post("/api/v1/price-alerts", json={"commodity": "Brinjal", "targetPerKg": 50 + i})).status_code == 201
        assert (await c.post("/api/v1/price-alerts", json={"commodity": "Brinjal", "targetPerKg": 99})).status_code == 409
