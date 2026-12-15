"""WhatsApp channel: Meta webhook security and idempotency, secure number linking (roles are never granted by
the chat), the farmer's voice → follow-up questions → review → confirmed listing, buyer privacy, a DARE offer
pushed to the farmer and accepted on WhatsApp, STOP/START, and FPO step-up for high-risk actions."""
import asyncio
import hashlib
import hmac
import json
import time
import uuid

import httpx
import pytest

from app.config import get_settings
from app.integrations import whatsapp as wa
from app.integrations.stt import FakeStt, set_stt
from app.models import Buyer, Farmer, RescueCase, User, WaContact, WaMessage
from app.routers import whatsapp as wa_router

from .conftest import needs_mongo
from .helpers import Api, staff_login

SECRET = "test-app-secret"
PNID = "123456789"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
OGG = b"OggS" + b"\x00" * 300
VOICE_TE = "నాకు 500 కేజీల టమోటాలు అమ్మాలి. రేపు పంట తీసుకెళ్లవచ్చు."


# ── pure: payload shapes and signatures ──
def test_payload_limits_and_signature():
    p = wa.buttons_payload("+919800000000", "x" * 2000, [wa.Button("a", "A very long button title indeed")])
    assert p["to"] == "919800000000" and len(p["interactive"]["body"]["text"]) == 1024
    assert len(p["interactive"]["action"]["buttons"][0]["reply"]["title"]) == 20
    with pytest.raises(ValueError):
        wa.buttons_payload("1", "x", [wa.Button(str(i), "b") for i in range(4)])
    with pytest.raises(ValueError):
        wa.list_payload("1", "x", "Pick", [wa.Section("s", [wa.Row(str(i), "r") for i in range(11)])])
    body = b'{"a":1}'
    good = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert wa.verify_signature("s3cret", body, good)
    assert not wa.verify_signature("s3cret", body + b" ", good)
    assert not wa.verify_signature("s3cret", body, None) and not wa.verify_signature("s3cret", body, "sha1=abc")


async def test_meta_client_media_download_and_send():
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, str(req.url), req.headers.get("authorization")))
        if req.url.path.endswith("/MEDIA1"):
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/x", "mime_type": "audio/ogg; codecs=opus",
                                             "file_size": 300})
        if req.url.host == "lookaside.fbsbx.com":
            return httpx.Response(200, content=OGG)
        return httpx.Response(200, json={"messages": [{"id": "wamid.OUT1"}]})

    c = wa.MetaCloudWhatsApp("PN", "tok", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    data, mime = await c.download_media("MEDIA1")
    assert data == OGG and mime == "audio/ogg"
    assert all(a == "Bearer tok" for _, _, a in seen)  # the media URL also needs the token
    assert await c.send(wa.text_payload("+91980", "hi")) == "wamid.OUT1"
    assert seen[-1][1] == "https://graph.facebook.com/v26.0/PN/messages"


# ── webhook + conversations ──
@pytest.fixture
def chan(monkeypatch):
    s = get_settings()
    for k, v in {"whatsapp_provider": "mock", "whatsapp_app_secret": SECRET, "whatsapp_verify_token": "verify-me",
                 "whatsapp_phone_number_id": PNID, "whatsapp_link_requires_sms_otp": True}.items():
        monkeypatch.setattr(s, k, v)
    monkeypatch.setattr(wa_router, "PROCESS_INLINE", True)
    mock = wa.MockWhatsApp()
    wa.set_wa_client(mock)
    yield mock
    wa.set_wa_client(None)


class Sim:
    def __init__(self, api: Api, mock: wa.MockWhatsApp):
        self.api, self.mock = api, mock

    async def post(self, body: dict, secret: str = SECRET) -> httpx.Response:
        raw = json.dumps(body).encode()
        sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        async with self.api.client() as c:
            return await c.post("/api/v1/whatsapp/webhook", content=raw,
                                headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"})

    @staticmethod
    def envelope(msgs: list[dict] = (), statuses: list[dict] = (), frm: str = "") -> dict:
        return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp", "metadata": {"phone_number_id": PNID},
            "contacts": [{"wa_id": frm, "profile": {"name": "Test"}}], "messages": list(msgs), "statuses": list(statuses)}}]}]}

    async def send(self, phone: str, wamid: str | None = None, **kind) -> None:
        frm = phone.lstrip("+")
        msg = {"from": frm, "id": wamid or f"wamid.{uuid.uuid4().hex}", "timestamp": str(int(time.time()))}
        if "text" in kind:
            msg |= {"type": "text", "text": {"body": kind["text"]}}
        elif "reply" in kind:
            msg |= {"type": "interactive", "interactive": {"type": "button_reply",
                                                           "button_reply": {"id": kind["reply"], "title": "x"}}}
        elif "audio" in kind:
            self.mock.media[kind["audio"]] = (OGG, "audio/ogg; codecs=opus")
            msg |= {"type": "audio", "audio": {"id": kind["audio"], "mime_type": "audio/ogg; codecs=opus", "voice": True}}
        elif "image" in kind:
            self.mock.media[kind["image"]] = (JPEG, "image/jpeg")
            msg |= {"type": "image", "image": {"id": kind["image"], "mime_type": "image/jpeg"}}
        elif "loc" in kind:
            msg |= {"type": "location", "location": {"latitude": kind["loc"][0], "longitude": kind["loc"][1]}}
        r = await self.post(self.envelope([msg], frm=frm))
        assert r.status_code == 200, r.text

    def ids(self, phone: str) -> list[str]:
        return self.mock.option_ids(phone)

    def text(self, phone: str) -> str:
        return self.mock.texts(phone)[-1]

    def all_text(self, phone: str) -> str:
        return "\n".join(self.mock.texts(phone))


async def _wait(pred, n=60):
    for _ in range(n):
        if await pred():
            return True
        await asyncio.sleep(0.05)
    return False


@needs_mongo
async def test_webhook_verification_signature_and_duplicates(db, chan):
    api = Api()
    sim = Sim(api, chan)
    async with api.client() as c:
        r = await c.get("/api/v1/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                                            "hub.challenge": "42"})
        assert r.status_code == 200 and r.text == "42"
        r = await c.get("/api/v1/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "nope",
                                                            "hub.challenge": "42"})
        assert r.status_code == 403
    phone = "+919811100001"
    msg = Sim.envelope([{"from": phone[1:], "id": "wamid.DUP", "timestamp": str(int(time.time())), "type": "text",
                         "text": {"body": "Hi"}}], frm=phone[1:])
    assert (await sim.post(msg, secret="wrong")).status_code == 401
    assert not await WaMessage.find_one(WaMessage.wamid == "wamid.DUP")
    await sim.post(msg)
    await sim.post(msg)  # Meta retry: same wamid
    assert await WaMessage.find({"wamid": "wamid.DUP"}).count() == 1
    assert len(chan.sent) == 1 and sim.ids(phone) == ["lang:te", "lang:en"]
    assert "పంట మిత్రకు స్వాగతం" in sim.text(phone)
    out = await WaMessage.find_one({"direction": "out", "waId": phone[1:]})
    await sim.post(Sim.envelope(statuses=[{"id": out.wamid, "status": "read"}]))
    await sim.post(Sim.envelope(statuses=[{"id": out.wamid, "status": "delivered"}]))  # late, out of order
    assert (await WaMessage.get(out.id)).status == "read"
    row = await WaMessage.find_one(WaMessage.wamid == "wamid.DUP")
    assert row.status == "processed" and row.payload is None and "Hi" in row.summary


@needs_mongo
async def test_new_farmer_links_by_sms_and_registers(db, chan):
    api = Api()
    sim = Sim(api, chan)
    phone = "+919811100002"
    await sim.send(phone, text="Hi")
    await sim.send(phone, reply="lang:en")
    assert sim.ids(phone) == ["role:farmer", "role:buyer", "role:transporter", "role:fpo"]
    await sim.send(phone, reply="role:farmer")
    assert "6-digit code" in sim.text(phone) and "3210" not in sim.text(phone)
    assert await User.find_one(User.phone == phone) is None  # nothing exists before the phone is proven
    await sim.send(phone, text="000000")
    assert "not right" in sim.text(phone)
    await sim.send(phone, text=api.last_code(phone))
    user = await User.find_one(User.phone == phone)
    assert user and user.role is None  # picking "Farmer" granted nothing
    c = await WaContact.find_one(WaContact.waId == phone[1:])
    assert c.userId == user.id and c.linkMethod == "sms_otp"
    assert "What is your name?" in sim.text(phone)
    for t in ("Ramesh", "Kavali"):
        await sim.send(phone, text=t)
    await sim.send(phone, text="Kavali")  # mandal
    await sim.send(phone, text="Nellore")
    await sim.send(phone, reply="f:reg:state:Andhra Pradesh")
    await sim.send(phone, text="12 years")
    await sim.send(phone, text="Tomato, onion")
    fpo_row = next(i for i in sim.ids(phone) if i.startswith("f:reg:fpo:") and i != "f:reg:fpo:none")
    await sim.send(phone, reply=fpo_row)
    await sim.send(phone, loc=(14.9, 79.99))
    await sim.send(phone, image="IMG-PROFILE")
    assert "Ramesh" in sim.text(phone) and "Tomato, Onion" in sim.text(phone)
    await sim.send(phone, reply="f:reg:ok")
    user = await User.get(user.id)
    f = await Farmer.find_one(Farmer.userId == user.id)
    assert user.role == "farmer" and user.photoKey and user.language == "en"
    assert f.village == "Kavali" and f.experienceYears == 12 and f.membershipStatus == "pending"
    assert f.crops == ["Tomato", "Onion"] and f.location.coordinates == [79.99, 14.9]
    assert "registered" in sim.all_text(phone)


@needs_mongo
async def test_fpo_role_is_never_granted_from_chat(db, chan):
    api = Api()
    sim = Sim(api, chan)
    phone = "+919811100003"
    await sim.send(phone, text="hello")
    await sim.send(phone, reply="lang:en")
    await sim.send(phone, reply="role:fpo")
    await sim.send(phone, text=api.last_code(phone))
    u = await User.find_one(User.phone == phone)
    assert u.role is None and u.fpoId is None
    assert "administrator" in sim.text(phone)
    await sim.send(phone, reply="o:m:payments")  # forged FPO button: no FPO menu, no data
    assert (await User.get(u.id)).role is None
    assert "Payment" not in sim.text(phone)


async def _linked_farmer(api: Api, sim: Sim, c, phone: str) -> dict:
    fpo = (await c.get("/api/v1/fpos")).json()[0]
    await api.farmer(c, phone, fpo["id"])
    code = (await c.post("/api/v1/whatsapp/link-code")).json()["code"]
    await sim.send(phone, text=f"LINK {code}")
    return fpo


@needs_mongo
async def test_voice_listing_review_confirm_offer_accept(db, chan):
    api = Api()
    sim = Sim(api, chan)
    set_stt(FakeStt(VOICE_TE))
    phone = "+919811100004"
    async with api.client() as c:
        fpo = await _linked_farmer(api, sim, c, phone)
        assert "f:m:sell" in sim.ids(phone)  # linked by app code, straight to the farmer menu
        farmer = await Farmer.find_one(Farmer.userId == (await User.find_one(User.phone == phone)).id)

        await sim.send(phone, audio="VOICE1")
        assert any(VOICE_TE in t for t in chan.texts(phone))
        assert sim.ids(phone)[0] == "f:sell:reason:unsold"  # crop, qty, pickup day heard; reason missing
        assert await RescueCase.find(RescueCase.farmerId == farmer.id).count() == 0
        await sim.send(phone, reply="f:sell:reason:unsold")
        assert sim.ids(phone) == ["f:sell:skip:minPricePerKg"]
        await sim.send(phone, text="12")
        await sim.send(phone, image="IMG-LOT1")
        await sim.send(phone, image="IMG-LOT2")
        await sim.send(phone, reply="f:sell:rmlast")  # replace a wrong photo
        await sim.send(phone, image="IMG-LOT3")
        await sim.send(phone, reply="f:sell:done")
        review = sim.text(phone)
        assert "500 kg" in review and "₹12/kg" in review and sim.ids(phone) == ["f:sell:submit", "f:sell:edit",
                                                                                 "f:sell:discard"]
        assert await RescueCase.find(RescueCase.farmerId == farmer.id).count() == 0  # nothing before Confirm
        await sim.send(phone, reply="f:sell:submit")
        await sim.send(phone, reply="f:sell:submit")  # double tap
        cases = await RescueCase.find(RescueCase.farmerId == farmer.id).to_list()
        assert len(cases) == 1
        case = cases[0]
        assert case.crop == "Tomato" and case.qtyKg == 500 and case.minPricePerKg == 12 and case.confirmedAt
        assert case.readyFrom and case.transcript == VOICE_TE and case.voiceNoteUrl
        assert [m.kind for m in case.photoMeta] == ["full_lot", "close_up"]
        assert case.extraction["fields"]["qtyKg"]["evidence"] == "500 కేజీ"

        # Buyer on WhatsApp: sees the lot, never the farmer's minimum price or identity
        buyer = await Buyer.find_one({})
        bphone = "+919811100005"
        bu = await User(phone=bphone, name="Buyer", role="buyer").insert()
        buyer.userId = bu.id
        await buyer.save()
        async with api.client() as bc:
            await api.login(bc, bphone)
            code = (await bc.post("/api/v1/whatsapp/link-code")).json()["code"]
        await sim.send(bphone, text=f"LINK {code}")
        await sim.send(bphone, reply="b:crop:Tomato")
        if f"b:lot:{case.id}" in sim.ids(bphone):
            await sim.send(bphone, reply=f"b:lot:{case.id}")
        btxt = sim.all_text(bphone)
        assert "₹12" not in btxt and "Minimum" not in btxt and "Test Farmer" not in btxt

        # FPO finds buyers → the farmer gets the offer on WhatsApp and accepts it there
        staff = api.client()
        async with staff as sc:
            await staff_login(api, sc, "+919811100006", farmer.fpoId)
            await c.patch(f"/api/v1/cases/{case.id}/grade", json={"A": 60, "B": 30, "C": 10})
            r = await sc.post(f"/api/v1/cases/{case.id}/plan")
            assert r.status_code == 201, r.text
            plan = r.json()
        if not plan["feasible"]:
            pytest.skip("seeded buyers gave no feasible plan")
        v = plan["version"]

        async def offered():
            return chan.option_ids(phone)[:1] == [f"f:acc:{case.id}:{v}"]
        assert await _wait(offered)
        assert "కొత్త కొనుగోలు ఆఫర్" in sim.text(phone)  # the farmer's language: Telugu
        assert sim.ids(phone) == [f"f:acc:{case.id}:{v}", f"f:rej:{case.id}:{v}", f"f:terms:{case.id}:{v}"]
        await sim.send(phone, reply=f"f:acc:{case.id}:{v}")
        assert "Accept these terms" not in sim.text(phone)  # the confirm card shows the terms themselves
        assert "You get (estimate)" in sim.text(phone) or "మీకు (అంచనా)" in sim.text(phone)
        ok = sim.ids(phone)[0]
        assert ok.startswith("ok:")
        await sim.send(phone, reply="ok:forged")  # wrong nonce runs nothing
        assert (await RescueCase.get(case.id)).status == "plan_ready"
        await sim.send(phone, reply=ok)
        assert (await RescueCase.get(case.id)).status == "accepted"
    _ = fpo


async def _has(chan, phone, needle):
    return any(needle in t for t in chan.texts(phone))


@needs_mongo
async def test_stop_start_and_business_initiated(db, chan):
    from app.services.notify import notify
    api = Api()
    sim = Sim(api, chan)
    phone = "+919811100007"
    async with api.client() as c:
        await _linked_farmer(api, sim, c, phone)
    u = await User.find_one(User.phone == phone)
    await sim.send(phone, text="STOP")
    n = len(chan.sent)
    await notify(u.id, "case.update", "Update", "Something happened", {})
    await asyncio.sleep(0.2)
    assert len(chan.sent) == n  # opted out: nothing business-initiated
    await sim.send(phone, text="hello")
    assert "START" in sim.text(phone)
    await sim.send(phone, text="START")
    await notify(u.id, "case.update", "Update", "Something happened", {})
    assert await _wait(lambda: _has(chan, phone, "Something happened"))
    # outside the 24-hour window only a template may be sent; with none configured, nothing goes out
    c = await WaContact.find_one(WaContact.waId == phone[1:])
    from datetime import timedelta

    from app.models import utcnow
    c.lastInboundAt = utcnow() - timedelta(hours=25)
    await c.save()
    n = len(chan.sent)
    await notify(u.id, "case.update", "Update", "Later news", {})
    await asyncio.sleep(0.2)
    assert len(chan.sent) == n


@needs_mongo
async def test_fpo_high_risk_action_needs_step_up(db, chan):
    api = Api()
    sim = Sim(api, chan)
    fphone, sphone = "+919811100008", "+919811100009"
    async with api.client() as c:
        await _linked_farmer(api, sim, c, fphone)
        fu = await User.find_one(User.phone == fphone)
        farmer = await Farmer.find_one(Farmer.userId == fu.id)
        r = await c.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": 800, "reason": "unsold"})
        case_id = r.json()["id"]
    async with api.client() as sc:
        await staff_login(api, sc, sphone, farmer.fpoId)
        code = (await sc.post("/api/v1/whatsapp/link-code")).json()["code"]
    await sim.send(sphone, text=f"LINK {code}")
    assert "o:m:listings" in sim.ids(sphone)
    await sim.send(sphone, reply="o:m:listings")
    assert f"o:case:{case_id}" in sim.ids(sphone)
    await sim.send(sphone, reply=f"o:rejc:{case_id}")
    await sim.send(sphone, text="Photos show a different crop")
    await sim.send(sphone, reply=sim.ids(sphone)[0])  # confirm
    assert "security code" in sim.text(sphone) or "SMS" in sim.text(sphone)
    assert (await RescueCase.get(case_id)).status != "cancelled"
    await sim.send(sphone, text="111111")
    assert (await RescueCase.get(case_id)).status != "cancelled"
    step_code = [t for p, t in api.sms.sent if p == sphone][-1][:6]
    await sim.send(sphone, text=step_code)
    case = await RescueCase.get(case_id)
    assert case.status == "cancelled" and case.verification.status == "rejected"
    from app.models import AuditLog
    assert await AuditLog.find_one({"action": "whatsapp.step_up"})
    assert await AuditLog.find_one({"action": "case.reject", "entityId": case_id})


@needs_mongo
async def test_transporter_registers_pending_and_buyer_offer_needs_fpo_verification(db, chan):
    from app.models import Transporter
    api = Api()
    sim = Sim(api, chan)
    phone = "+919811100010"
    await sim.send(phone, text="Hi")
    await sim.send(phone, reply="lang:en")
    await sim.send(phone, reply="role:transporter")
    await sim.send(phone, text=api.last_code(phone))
    await sim.send(phone, text="Sai Transport")
    await sim.send(phone, reply=sim.ids(phone)[0])  # FPO
    await sim.send(phone, text="ap03 tx 1234")
    await sim.send(phone, reply="t:reg:vtype:0")
    await sim.send(phone, text="1000 kg")
    await sim.send(phone, loc=(13.55, 78.5))
    await sim.send(phone, reply="t:reg:ok")
    u = await User.find_one(User.phone == phone)
    t = await Transporter.find_one(Transporter.userId == u.id)
    assert u.role == "transporter" and t.status == "pending" and t.vehicles[0].vehicleNo == "AP03TX1234"
    await sim.send(phone, reply="t:m:accept")
    assert "No trips" in sim.text(phone)

    bphone = "+919811100011"
    await sim.send(bphone, text="Hi")
    await sim.send(bphone, reply="lang:en")
    await sim.send(bphone, reply="role:buyer")
    await sim.send(bphone, text=api.last_code(bphone))
    for txt in ("Lakshmi", "Lakshmi Traders"):
        await sim.send(bphone, text=txt)
    await sim.send(bphone, reply="b:reg:type:retail")
    await sim.send(bphone, text="Tirupati")
    await sim.send(bphone, text="Tomato")
    await sim.send(bphone, reply="b:reg:grades:AB")
    await sim.send(bphone, reply="b:reg:skip:gstin")
    await sim.send(bphone, loc=(13.63, 79.42))
    await sim.send(bphone, reply="b:reg:ok")
    b = await Buyer.find_one(Buyer.businessName == "Lakshmi Traders")
    assert b and not b.verified and b.acceptedGrades == ["A", "B"]
    case = await RescueCase.find_one({"status": {"$in": ["searching", "plan_ready"]}})
    if case is None:
        return
    await sim.send(bphone, reply=f"b:offer:{case.id}")
    await sim.send(bphone, text="A 20 B 15")
    await sim.send(bphone, text="300")
    await sim.send(bphone, reply=sim.ids(bphone)[0])
    assert "verified" in sim.text(bphone)  # the API's own rule: the lot's FPO must verify the buyer first
