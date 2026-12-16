"""Super admin console: overview/health, FPO registration, account suspension, FPO roles, alerts, audit, broadcast."""
import pytest
from beanie import PydanticObjectId

from app.models import AuthSession, Buyer, Notification, Shipment, User

from .conftest import needs_mongo
from .helpers import Api, staff_login

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


async def _admin(api, c, phone="+919888000001"):
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role = "super_admin"
    await u.save()
    return u


async def test_only_super_admin_and_overview_health(db, api):
    async with api.client() as sa, api.client() as staff:
        await _admin(api, sa)
        fpo = (await sa.get("/api/v1/fpos")).json()[0]
        await staff_login(api, staff, "+919888000002", PydanticObjectId(fpo["id"]), role="fpo_admin")
        for path in ("/api/v1/admin/overview", "/api/v1/admin/fpos", "/api/v1/admin/users", "/api/v1/admin/alerts",
                     "/api/v1/admin/audit", "/api/v1/admin/disputes"):
            assert (await staff.get(path)).status_code == 403, path
            assert (await sa.get(path)).status_code == 200, path
        o = (await sa.get("/api/v1/admin/overview")).json()
        assert o["health"]["database"] is True and o["health"]["ledgerReconciled"] is True
        assert o["fpos"] >= 1 and o["usersByRole"]["super_admin"] == 1


async def test_fpo_registration_and_staff_role_assignment(db, api):
    async with api.client() as sa, api.client() as newbie, api.client() as farmer:
        await _admin(api, sa)
        r = await sa.post("/api/v1/admin/fpos", json={"name": "Punganur Tomato Growers FPO", "district": "Chittoor",
                                                      "lat": 13.37, "lng": 78.57, "registrationNo": "FPO/AP/2026/123"})
        assert r.status_code == 201
        fid = r.json()["id"]
        assert (await sa.post("/api/v1/admin/fpos", json={"name": "Punganur Tomato Growers FPO", "district": "Chittoor",
                                                          "lat": 13.37, "lng": 78.57})).status_code == 409
        assert any(f["id"] == fid and f["farmers"] == 0 for f in (await sa.get("/api/v1/admin/fpos")).json())
        await api.login(newbie, "+919888000003")
        u = await User.find_one(User.phone == "+919888000003")
        r = await sa.post(f"/api/v1/admin/users/{u.id}/fpo-role", json={"role": "fpo_admin", "fpoId": fid})
        assert r.status_code == 200 and r.json()["role"] == "fpo_admin"
        assert (await newbie.get("/api/v1/fpo/overview")).status_code == 200
        # a farmer account cannot be turned into FPO staff
        await api.farmer(farmer, "+919888000004")
        fu = await User.find_one(User.phone == "+919888000004")
        assert (await sa.post(f"/api/v1/admin/users/{fu.id}/fpo-role", json={"role": "fpo_staff", "fpoId": fid})).status_code == 409


async def test_suspend_blocks_access_and_revokes_sessions(db, api):
    async with api.client() as sa, api.client() as farmer:
        me = await _admin(api, sa)
        await api.farmer(farmer, "+919888000005")
        u = await User.find_one(User.phone == "+919888000005")
        assert (await farmer.get("/api/v1/me")).status_code == 200
        r = await sa.post(f"/api/v1/admin/users/{u.id}/status", json={"status": "suspended", "reason": "fake listings"})
        assert r.status_code == 200
        assert (await farmer.get("/api/v1/me")).status_code == 403
        assert await AuthSession.find({"userId": u.id, "revokedAt": None}).count() == 0
        assert (await sa.post(f"/api/v1/admin/users/{me.id}/status", json={"status": "suspended", "reason": "oops"})).status_code == 409
        await sa.post(f"/api/v1/admin/users/{u.id}/status", json={"status": "active", "reason": "checked"})
        logs = (await sa.get(f"/api/v1/admin/audit?entity=users&entityId={u.id}")).json()
        assert [x["action"] for x in logs][:2] == ["user.active", "user.suspended"]
        users = (await sa.get("/api/v1/admin/users?q=9888000005")).json()
        assert len(users) == 1 and users[0]["status"] == "active"


async def test_alerts_flag_repeated_cancellations_and_broadcast_reaches_role(db, api):
    async with api.client() as sa, api.client() as farmer:
        await _admin(api, sa)
        b = await Buyer.find_one({})
        for st in ("cancelled", "lapsed"):
            await Shipment(planId=PydanticObjectId(), caseId=PydanticObjectId(), buyerId=b.id, kg=50, status=st).insert()
        al = (await sa.get("/api/v1/admin/alerts")).json()
        assert any(a["kind"] == "buyer_cancellations" and a["entityId"] == str(b.id) for a in al)
        await api.farmer(farmer, "+919888000006")
        r = await sa.post("/api/v1/admin/broadcast", json={"role": "farmer", "title": "Heavy rain tomorrow",
                                                           "body": "Harvest ripe tomatoes today if you can."})
        assert r.status_code == 201 and r.json()["recipients"] >= 1
        u = await User.find_one(User.phone == "+919888000006")
        assert await Notification.find({"userId": u.id, "type": "broadcast"}).count() == 1
        assert any(n["title"] == "Heavy rain tomorrow" for n in (await farmer.get("/api/v1/notifications")).json())
