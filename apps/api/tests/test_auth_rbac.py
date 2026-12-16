"""Phone OTP auth, refresh rotation, RBAC and the farmer flow through the HTTP API."""
import pytest

from app.models import AuditLog, Fpo, OtpSession, User

from .conftest import needs_mongo
from .helpers import Api

pytestmark = needs_mongo


@pytest.fixture
def api():
    return Api()


async def test_otp_login_creates_user_and_onboarding(db, api):
    async with api.client() as c:
        body = await api.login(c, "+919800000001")
        assert body["isNewUser"] is True and body["user"]["role"] is None
        me = (await c.get("/api/v1/me")).json()
        assert me["onboardingComplete"] is False
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        out = await api.farmer(c, "+919800000001", fpo["id"])
        assert out["user"]["role"] == "farmer" and out["onboardingComplete"] is True
        assert out["farmer"]["upiId"] == "te****er@okaxis"  # masked before storage
    otp = await OtpSession.find_one(OtpSession.phone == "+919800000001")
    assert otp is None  # one-time
    assert await AuditLog.find(AuditLog.action == "farmer.onboarded").count() == 1


async def test_wrong_code_is_limited(db, api):
    async with api.client() as c:
        await c.post("/api/v1/auth/otp/request", json={"phone": "+919800000002"})
        for _ in range(5):
            r = await c.post("/api/v1/auth/otp/verify", json={"phone": "+919800000002", "code": "000000"})
            assert r.status_code in (400,)
        r = await c.post("/api/v1/auth/otp/verify", json={"phone": "+919800000002",
                                                          "code": api.last_code("+919800000002")})
        assert r.status_code == 429


async def test_otp_request_rate_limit(db, api):
    async with api.client() as c:
        codes = [(await c.post("/api/v1/auth/otp/request", json={"phone": "+919800000003"})).status_code
                 for _ in range(6)]
    assert codes == [200] * 5 + [429]


async def test_otp_input_validation(db, api):
    async with api.client() as c:
        assert (await c.post("/api/v1/auth/otp/request", json={"phone": "98000"})).status_code == 422
        assert (await c.post("/api/v1/auth/otp/verify", json={"phone": "+919800000004", "code": "12"})).status_code == 422


async def test_web_refresh_rotation_and_reuse_detection(db, api):
    async with api.client() as c:
        await api.login(c, "+919800000005")
        first = c.cookies.get("hr_refresh")
        assert first
        r = await c.post("/api/v1/auth/refresh")
        assert r.status_code == 200
        second = c.cookies.get("hr_refresh")
        assert second and second != first
        # Re-using the rotated token kills the whole family, including the newest token.
        c.cookies.clear()
        r = await c.post("/api/v1/auth/refresh", json={"refreshToken": first})
        assert r.status_code == 401
        r = await c.post("/api/v1/auth/refresh", json={"refreshToken": second})
        assert r.status_code == 401


async def test_mobile_gets_refresh_token_in_body_and_logout(db, api):
    async with api.client() as c:
        body = await api.login(c, "+919800000006", mobile=True)
        rt = body["refreshToken"]
        assert rt and "hr_refresh" not in c.cookies
        r = await c.post("/api/v1/auth/refresh", json={"refreshToken": rt}, headers={"X-Client": "mobile"})
        rt2 = r.json()["refreshToken"]
        assert (await c.post("/api/v1/auth/logout", json={"refreshToken": rt2})).status_code == 204
        assert (await c.post("/api/v1/auth/refresh", json={"refreshToken": rt2})).status_code == 401


async def test_rbac(db, api):
    async with api.client() as farmer_c, api.client() as other_c, api.client() as anon:
        await api.farmer(farmer_c, "+919800000007")
        assert (await anon.get("/api/v1/me")).status_code == 401
        assert (await farmer_c.get("/api/v1/fpo/overview")).status_code == 403
        r = await farmer_c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 500, "reason": "price_crash",
                                                        "grade": {"A": 50, "B": 30, "C": 20}})
        case_id = r.json()["id"]
        await api.login(other_c, "+919800000008")
        await other_c.post("/api/v1/me/onboarding/buyer", json={
            "name": "B", "businessName": "Test Buyer", "type": "retail", "location": {"lat": 13.6, "lng": 79.4},
            "city": "Tirupati", "acceptedCrops": ["Tomato"], "acceptedGrades": ["A"]})
        assert (await other_c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 5, "reason": "other"})).status_code == 403
        assert (await other_c.get(f"/api/v1/cases/{case_id}")).status_code == 404
        # A farmer cannot become a buyer with the same account
        r = await farmer_c.post("/api/v1/me/onboarding/buyer", json={
            "name": "B", "businessName": "X Y", "type": "retail", "location": {"lat": 13.6, "lng": 79.4},
            "city": "T", "acceptedCrops": ["Tomato"], "acceptedGrades": ["A"]})
        assert r.status_code == 409


async def test_suspended_user_is_blocked(db, api):
    async with api.client() as c:
        await api.farmer(c, "+919800000009")
        u = await User.find_one(User.phone == "+919800000009")
        u.status = "suspended"
        await u.save()
        assert (await c.get("/api/v1/me")).status_code == 403


async def test_farmer_flow_matches_demo_numbers(db, api):
    async with api.client() as c:
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        await api.farmer(c, "+919800000010", fpo["id"])
        r = await c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled",
                                                "hoursLeft": 36, "grade": {"A": 50, "B": 30, "C": 20}})
        assert r.status_code == 201, r.text
        case = r.json()
        assert case["caseNo"] == "HR-1042" and case["baselinePricePerKg"] == 3
        plan = (await c.post(f"/api/v1/cases/{case['id']}/plan")).json()
        assert (plan["version"], plan["net"], plan["baseline"]) == (1, 7836, 3000)
        r = await c.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
        assert r.status_code == 200 and len(r.json()["shipments"]) == 3
        again = await c.post(f"/api/v1/cases/{case['id']}/plans/1/accept")  # idempotent double tap
        assert [s["id"] for s in again.json()["shipments"]] == [s["id"] for s in r.json()["shipments"]]
        detail = (await c.get(f"/api/v1/cases/{case['id']}")).json()
        assert detail["case"]["status"] == "accepted" and len(detail["plans"]) == 1
        mine = (await c.get("/api/v1/cases")).json()
        assert [x["caseNo"] for x in mine] == ["HR-1042"]


async def test_fpo_dashboard_endpoints(db, api):
    fpo = await Fpo.find_one({})
    async with api.client() as c:
        await api.login(c, "+919800000011")
        u = await User.find_one(User.phone == "+919800000011")
        u.role, u.fpoId = "fpo_admin", fpo.id
        await u.save()
        ov = (await c.get("/api/v1/fpo/overview")).json()
        assert ov["fpoName"].startswith("Madanapalle") and ov["liveCase"]["caseNo"] == "HR-1041"
        assert ov["liveCase"]["activePlan"]["net"] == 7836 and len(ov["weekly"]) == 7
        page = (await c.get("/api/v1/fpo/cases", params={"q": "1041"})).json()
        assert page["total"] == 1
        buyers = (await c.get("/api/v1/fpo/buyers")).json()
        assert len(buyers) == 6 and all(b["openOffers"] for b in buyers)
        r = await c.post(f"/api/v1/fpo/buyers/{buyers[0]['id']}", json={"action": "suspend"})
        assert r.json()["status"] == "suspended"
        s = (await c.get("/api/v1/fpo/settings")).json()["settings"]
        r = await c.put("/api/v1/fpo/settings", json={**s, "handlingPerKg": 0.6})
        assert r.json()["settings"]["handlingPerKg"] == 0.6
        csv = await c.get("/api/v1/fpo/reports.csv")
        assert csv.status_code == 200 and "HR-1041" in csv.text
        assert len((await c.get("/api/v1/fpo/farmers")).json()) == 7
    assert await AuditLog.find(AuditLog.action == "fpo.settings_updated").count() == 1
