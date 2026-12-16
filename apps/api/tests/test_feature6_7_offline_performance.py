"""Feature 6 (server side of offline mode) and feature 7 (farmer performance analytics)."""
import datetime as dt

import pytest
from beanie import PydanticObjectId

from app.models import Farmer, RescueCase
from app.services import plans as plan_svc
from app.services.performance import WEIGHTS, responsiveness_points, score

from .conftest import needs_mongo
from .flows import new_case, phone, settled_sale
from .helpers import Api, staff_login


def test_score_is_weighted_transparent_and_renormalised():
    full = score({"rescueRate": 100, "listingAccuracy": 100, "responsiveness": 100, "participation": 100,
                  "paymentFollowUp": 100})
    assert full["score"] == 100 and sum(p["weight"] for p in full["parts"]) == sum(WEIGHTS.values())
    part = score({"rescueRate": 50, "listingAccuracy": None, "responsiveness": None, "participation": 100,
                  "paymentFollowUp": None})
    # (50·30 + 100·15) / 45 = 66.7
    assert part["score"] == 67 and set(part["missing"]) == {"listingAccuracy", "responsiveness", "paymentFollowUp"}
    assert score(dict.fromkeys(WEIGHTS)) == {"score": None, "parts": [], "note": "Not enough records yet"}
    assert [responsiveness_points(h) for h in (0.5, 2, 13, 24, 40)] == [100.0, 100.0, 50.0, 0.0, 0.0]


@pytest.fixture
def api():
    return Api()


@needs_mongo
async def test_offline_bundle_is_compact_cacheable_and_private(db, api):
    async with api.client() as farmer, api.client() as other:
        case = await new_case(api, farmer)
        await farmer.post("/api/v1/farm/expenses", json={"category": "seed", "amountPaise": 1000,
                                                         "spentOn": dt.date.today().isoformat(), "caseId": case["id"]})
        r = await farmer.get("/api/v1/farm/offline-bundle")
        assert r.status_code == 200, r.text
        b = r.json()
        assert {"cases", "prices", "expenses", "harvests", "profit", "performance", "etag"} <= set(b)
        assert b["cases"][0]["id"] == case["id"] and len(b["expenses"]) == 1 and "Tomato" in b["prices"]
        etag = r.headers["etag"]
        again = await farmer.get("/api/v1/farm/offline-bundle", headers={"If-None-Match": etag})
        assert again.status_code == 304 and again.content == b""
        await farmer.post("/api/v1/farm/expenses", json={"category": "labour", "amountPaise": 500,
                                                         "spentOn": dt.date.today().isoformat(), "crop": "Tomato"})
        changed = await farmer.get("/api/v1/farm/offline-bundle", headers={"If-None-Match": etag})
        assert changed.status_code == 200 and changed.headers["etag"] != etag
        await api.farmer(other, phone(), None)
        ob = (await other.get("/api/v1/farm/offline-bundle")).json()
        assert ob["cases"] == [] and ob["expenses"] == []


@needs_mongo
async def test_performance_from_real_records_and_never_feeds_the_planner(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as lazy:
        sale = await settled_sale(api, farmer, staff)
        await RescueCase.get_pymongo_collection().update_one({"_id": PydanticObjectId(sale["case"]["id"])},
                                                             {"$set": {"qtyWeighedKg": 900}})
        me = (await farmer.get("/api/v1/farm/performance")).json()
        assert me["lots"]["reported"] == 1 and me["earnings"]["settledNetPaise"] > 0
        assert me["earnings"]["receivedPaise"] == sum(p.receivedPaise for p in sale["payments"])
        assert me["listing"]["avgGapPct"] == 10.0 and me["payments"]["followedUp"] == len(sale["payments"])
        comps = {p["component"]: p for p in me["score"]["parts"]}
        assert comps["listingAccuracy"]["points"] == 90.0 and comps["paymentFollowUp"]["points"] == 100.0
        assert 0 <= me["score"]["score"] <= 100 and "Never used" in me["disclaimer"]
        # a member with no activity: no invented score
        await api.farmer(lazy, phone(), (await farmer.get("/api/v1/fpos")).json()[0]["id"])
        assert (await lazy.get("/api/v1/farm/performance")).json()["score"]["score"] is None

        # FPO view lists members; staff of the FPO only
        r = await staff.get("/api/v1/fpo/farmers/performance?sort=earnings")
        assert r.status_code == 200, r.text
        rows = r.json()["farmers"]
        assert rows[0]["farmerId"] == me["farmerId"] and r.json()["totals"]["lotsRescued"] >= 0
        assert (await staff.get(f"/api/v1/fpo/farmers/{me['farmerId']}/performance")).json()["farmerId"] == me["farmerId"]
        assert (await farmer.get("/api/v1/fpo/farmers/performance")).status_code == 403

        # planner inputs do not change with the score: same candidates before and after computing it
        f = await Farmer.get(PydanticObjectId(me["farmerId"]))
        c2 = await new_case(api, farmer, onboard=False)
        rc = await RescueCase.get(PydanticObjectId(c2["id"]))
        before, _ = await plan_svc.gather_candidates(rc)
        await staff.get("/api/v1/fpo/farmers/performance")
        after, _ = await plan_svc.gather_candidates(rc)
        assert before == after and f.membershipStatus == (await Farmer.get(f.id)).membershipStatus
        other_fpo_staff = api.client()
        async with other_fpo_staff as o:
            from app.models import Fpo, GeoPoint
            far = await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
            await staff_login(api, o, phone("+91976"), far.id, role="fpo_staff")
            assert (await o.get(f"/api/v1/fpo/farmers/{me['farmerId']}/performance")).status_code == 404
            assert (await o.get("/api/v1/fpo/farmers/performance")).json()["farmers"] == []


def test_browsers_may_send_if_none_match_and_read_etag():
    """The Expo web build sends If-None-Match cross-origin; the CORS preflight must allow it (found by e2e)."""
    from fastapi.testclient import TestClient

    from app.main import app
    r = TestClient(app).options("/api/v1/farm/offline-bundle", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization,if-none-match"})
    assert r.status_code == 200
    assert "if-none-match" in r.headers["access-control-allow-headers"].lower()
