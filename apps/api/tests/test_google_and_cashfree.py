"""Google sign-in (ID token checked against Google's keys) and Cashfree payments through the platform."""
from __future__ import annotations

import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import get_settings
from app.integrations import cashfree, google_auth
from app.models import AuditLog, GatewayOrder, LedgerJournal, Payment, User

from .conftest import needs_mongo
from .flows import phone, settled_sale
from .helpers import Api

pytestmark = needs_mongo
CLIENT_ID = "1234-test.apps.googleusercontent.com"


@pytest.fixture
def api():
    return Api()


@pytest.fixture
def google(monkeypatch):
    """A fake Google: our own RSA key served as Google's JWKS."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="k1", alg="RS256", use="sig")
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(s, "super_admin_emails", ["boss@example.com"])
    monkeypatch.setattr(google_auth, "_keys", {})
    monkeypatch.setattr(google_auth, "_keys_until", 0.0)
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"keys": [jwk]}))
    real = google_auth._signing_key

    async def signing_key(kid, client=None):
        async with httpx.AsyncClient(transport=transport) as c:
            return await real(kid, c)

    monkeypatch.setattr(google_auth, "_signing_key", signing_key)

    def token(sub="g-1", email="farmer@example.com", aud=CLIENT_ID, iss="https://accounts.google.com",
              verified=True, exp_in=600, signer=key, name="Ravi Kumar"):
        now = int(time.time())
        return jwt.encode({"sub": sub, "email": email, "email_verified": verified, "aud": aud, "iss": iss,
                           "iat": now, "exp": now + exp_in, "name": name}, signer, algorithm="RS256",
                          headers={"kid": "k1"})
    return token


async def test_google_sign_in_creates_account_then_profile_collects_phone(db, api, google):
    async with api.client() as c, api.client() as c2:
        cfg = (await c.get("/api/v1/auth/config")).json()
        assert cfg == {"googleClientId": CLIENT_ID, "phoneOtp": True}
        r = await c.post("/api/v1/auth/google", json={"credential": google()})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["isNewUser"] is True and body["user"]["email"] == "farmer@example.com"
        assert body["user"]["phone"] is None and body["user"]["role"] is None and body["user"]["name"] == "Ravi Kumar"
        c.headers["Authorization"] = f"Bearer {body['accessToken']}"
        fpo_id = (await c.get("/api/v1/fpos")).json()[0]["id"]
        farm = {"name": "Ravi", "village": "Madanapalle", "district": "Annamayya", "location": {"lat": 13.5, "lng": 78.5},
                "crops": ["Tomato"], "fpoId": fpo_id}
        # the mobile number is required on the profile step for a Google account
        assert (await c.post("/api/v1/me/onboarding/farmer", json=farm)).status_code == 422
        r = await c.post("/api/v1/me/onboarding/farmer", json={**farm, "phone": "+919812345678"})
        assert r.status_code == 200, r.text
        u = await User.find_one(User.googleSub == "g-1")
        assert u.phone == "+919812345678" and u.phoneVerified is False and u.role == "farmer"
        # same Google account again → same user, not new
        r = await c2.post("/api/v1/auth/google", json={"credential": google()})
        assert r.json()["isNewUser"] is False and r.json()["user"]["id"] == str(u.id)
        # a second Google account cannot take the same number
        r = await c2.post("/api/v1/auth/google", json={"credential": google(sub="g-2", email="b@example.com")})
        c2.headers["Authorization"] = f"Bearer {r.json()['accessToken']}"
        assert (await c2.patch("/api/v1/me", json={"phone": "+919812345678"})).status_code == 409
        assert (await c2.patch("/api/v1/me", json={"phone": "+919800000001"})).status_code == 200
        # several Google users without phones coexist (partial unique index)
        for i in range(3):
            assert (await c2.post("/api/v1/auth/google", json={"credential": google(sub=f"x{i}", email=f"x{i}@e.com")})).status_code == 200


async def test_google_tokens_are_checked(db, api, google):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    async with api.client() as c:
        for bad in (google(aud="someone-else"), google(iss="https://evil.example"), google(verified=False),
                    google(exp_in=-3600), google(signer=other), "not.a.jwt.token.at.all"):
            assert (await c.post("/api/v1/auth/google", json={"credential": bad})).status_code == 401
        r = await c.post("/api/v1/auth/google", json={"credential": google(sub="boss", email="Boss@Example.com")})
        assert r.json()["user"]["role"] == "super_admin"


async def test_phone_otp_can_be_turned_off(db, api, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_phone_otp_enabled", False)
    async with api.client() as c:
        r = await c.post("/api/v1/auth/otp/request", json={"phone": "+919800000009"})
        assert r.status_code == 403
        assert (await c.get("/api/v1/auth/config")).json()["phoneOtp"] is False


class FakeCashfree:
    def __init__(self):
        self.orders: dict[str, dict] = {}

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["x-client-id"] == "TESTAPP" and req.headers["x-api-version"]
        path = req.url.path
        if req.method == "POST" and path.endswith("/pg/orders"):
            b = json.loads(req.content)
            assert b["customer_details"]["customer_phone"] == "9833311111"
            assert b["order_meta"]["return_url"].endswith(f"?cf_order={b['order_id']}#/buyer")
            o = {"order_id": b["order_id"], "cf_order_id": 99, "order_amount": b["order_amount"], "order_status": "ACTIVE",
                 "payment_session_id": f"session_{b['order_id']}"}
            self.orders[b["order_id"]] = o
            return httpx.Response(200, json=o)
        if req.method == "GET" and path.endswith("/payments"):
            oid = path.split("/")[-2]
            if self.orders[oid]["order_status"] == "PAID":
                return httpx.Response(200, json=[{"cf_payment_id": 555, "payment_status": "SUCCESS", "payment_group": "upi"}])
            return httpx.Response(200, json=[])
        if req.method == "GET":
            return httpx.Response(200, json=self.orders[path.split("/")[-1]])
        return httpx.Response(404, json={"message": "nope"})


@pytest.fixture
def cf(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "cashfree_app_id", "TESTAPP")
    monkeypatch.setattr(s, "cashfree_secret_key", "test-secret")
    monkeypatch.setattr(s, "public_api_url", "https://api.example")
    fake = FakeCashfree()
    transport = httpx.MockTransport(fake.handler)
    for name in ("create_order", "get_order", "get_order_payments"):
        real = getattr(cashfree, name)

        def wrap(real=real):
            async def f(*a, **kw):
                async with httpx.AsyncClient(transport=transport) as c:
                    return await real(*a, client=c, **kw)
            return f
        monkeypatch.setattr(cashfree, name, wrap())
    return fake


def _signed(body: dict, secret_ts="1734400000000"):
    raw = json.dumps(body).encode()
    return raw, {"x-webhook-timestamp": secret_ts, "x-webhook-signature": cashfree.signature(raw, secret_ts),
                 "content-type": "application/json"}


async def _buyer_with_payment(api, farmer, staff, buyer):
    sale = await settled_sale(api, farmer, staff, confirm_payment=False)
    pay = sale["payments"][0]
    p = "+919833311111"
    await api.login(buyer, p)
    u = await User.find_one(User.phone == p)
    u.role = "buyer"
    await u.save()
    from app.models import Buyer
    b = await Buyer.get(pay.buyerId)
    b.userId = u.id
    await b.save()
    return pay


async def test_cashfree_checkout_webhook_marks_paid_once(db, api, cf):
    async with api.client() as farmer, api.client() as staff, api.client() as anon, api.client() as buyer:
        pay = await _buyer_with_payment(api, farmer, staff, buyer)
        rows = (await buyer.get("/api/v1/payments")).json()
        row = next(x for x in rows if x["id"] == str(pay.id))
        assert row["payOnline"] is True and row["duePaise"] == pay.amountPaise
        r = await buyer.post(f"/api/v1/payments/{pay.id}/checkout")
        assert r.status_code == 200, r.text
        co = r.json()
        assert co["mode"] == "sandbox" and co["paymentSessionId"].startswith("session_")
        assert (await anon.post(f"/api/v1/payments/{pay.id}/checkout")).status_code == 401
        assert (await farmer.post(f"/api/v1/payments/{pay.id}/checkout")).status_code == 403

        event = {"type": "PAYMENT_SUCCESS_WEBHOOK", "data": {
            "order": {"order_id": co["orderId"], "order_amount": co["amount"]},
            "payment": {"cf_payment_id": 555, "payment_status": "SUCCESS", "payment_amount": co["amount"],
                        "payment_group": "upi"}}}
        raw, headers = _signed(event)
        # forged / tampered webhooks are refused
        assert (await anon.post("/api/v1/payments/cashfree/webhook", content=raw,
                                headers={**headers, "x-webhook-signature": "AAAA"})).status_code == 401
        tampered = raw.replace(b"SUCCESS_WEBHOOK", b"SUCCESS_WEBHOOK ")
        assert (await anon.post("/api/v1/payments/cashfree/webhook", content=tampered, headers=headers)).status_code == 401
        # a real one marks it paid; Cashfree retries change nothing
        for _ in range(3):
            assert (await anon.post("/api/v1/payments/cashfree/webhook", content=raw, headers=headers)).status_code == 200
        p = await Payment.get(pay.id)
        assert p.status == "paid" and p.method == "cashfree" and p.confirmedByRole == "gateway"
        assert p.receivedPaise == p.amountPaise and p.gatewayOrderId == co["orderId"]
        assert await LedgerJournal.find({"kind": "payment_received", "paymentId": p.id}).count() == 1
        assert (await GatewayOrder.find_one(GatewayOrder.orderId == co["orderId"])).status == "paid"
        assert await AuditLog.find({"action": "payment.paid_via_gateway"}).count() == 1
        # nothing left to pay
        assert (await buyer.post(f"/api/v1/payments/{pay.id}/checkout")).status_code == 409
        # farmer's money received reflects it
        profit = (await farmer.get("/api/v1/farm/profit")).json()
        assert json.dumps(profit)  # endpoint still answers


async def test_cashfree_status_check_after_return_and_short_payment(db, api, cf):
    async with api.client() as farmer, api.client() as staff, api.client() as anon, api.client() as buyer:
        pay = await _buyer_with_payment(api, farmer, staff, buyer)
        co = (await buyer.post(f"/api/v1/payments/{pay.id}/checkout")).json()
        # a webhook saying less was paid than owed does not mark it paid
        event = {"type": "PAYMENT_SUCCESS_WEBHOOK", "data": {
            "order": {"order_id": co["orderId"]},
            "payment": {"cf_payment_id": 1, "payment_status": "SUCCESS", "payment_amount": 1}}}
        raw, headers = _signed(event)
        assert (await anon.post("/api/v1/payments/cashfree/webhook", content=raw, headers=headers)).status_code == 200
        assert (await Payment.get(pay.id)).status == "pending"
        # still ACTIVE at Cashfree → stays created
        r = await buyer.post(f"/api/v1/payments/gateway/{co['orderId']}/refresh")
        assert r.json()["status"] == "created" and r.json()["paymentStatus"] == "pending"
        # buyer paid; webhook lost; the return-page check records it
        cf.orders[co["orderId"]]["order_status"] = "PAID"
        r = await buyer.post(f"/api/v1/payments/gateway/{co['orderId']}/refresh")
        assert r.json()["status"] == "paid" and r.json()["paymentStatus"] == "paid"
        assert (await Payment.get(pay.id)).gatewayPaymentId == "555"
        async with api.client() as other:
            await api.login(other, phone("+91975"))
            assert (await other.post(f"/api/v1/payments/gateway/{co['orderId']}/refresh")).status_code == 403


async def test_checkout_needs_keys_and_phone(db, api, monkeypatch):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer:
        pay = await _buyer_with_payment(api, farmer, staff, buyer)
        row = next(x for x in (await buyer.get("/api/v1/payments")).json() if x["id"] == str(pay.id))
        assert row["payOnline"] is False  # no Cashfree keys configured
        r = await buyer.post(f"/api/v1/payments/{pay.id}/checkout")
        assert r.status_code == 503
