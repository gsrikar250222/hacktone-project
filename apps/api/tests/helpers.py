import re

import httpx

from app.integrations.grading import NoGrader, set_grader
from app.integrations.routing import HaversineRouter, set_router
from app.integrations.sms import MemorySms, NoWhatsApp, set_sms, set_whatsapp
from app.integrations.storage import MemoryStorage, set_storage
from app.integrations.stt import NoStt, set_stt
from app.main import create_app

DEMO_FPO_LOC = {"lat": 13.55, "lng": 78.50}


class Api:
    """Test client that logs in through the real OTP flow."""

    def __init__(self):
        self.sms = MemorySms()
        set_sms(self.sms)
        self.storage = MemoryStorage()
        set_storage(self.storage)
        set_stt(NoStt())
        set_grader(NoGrader())
        set_router(HaversineRouter())
        set_whatsapp(NoWhatsApp())
        self.app = create_app(with_lifespan=False)

    def client(self, **kw) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=("10.0.0.1", 1234)),
                                 base_url="https://t", **kw)

    def last_code(self, phone: str) -> str:
        text = [t for p, t in self.sms.sent if p == phone][-1]
        return re.search(r"\d{6}", text).group(0)

    async def login(self, c: httpx.AsyncClient, phone: str, mobile: bool = False) -> dict:
        r = await c.post("/api/v1/auth/otp/request", json={"phone": phone, "language": "en"})
        assert r.status_code == 200, r.text
        headers = {"X-Client": "mobile"} if mobile else {}
        r = await c.post("/api/v1/auth/otp/verify", json={"phone": phone, "code": self.last_code(phone)},
                         headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        c.headers["Authorization"] = f"Bearer {body['accessToken']}"
        return body

    async def farmer(self, c, phone: str, fpo_id: str | None = None, **over) -> dict:
        await self.login(c, phone)
        r = await c.post("/api/v1/me/onboarding/farmer", json={
            "name": "Test Farmer", "village": "Madanapalle", "district": "Annamayya", "location": DEMO_FPO_LOC,
            "crops": ["Tomato"], "fpoId": fpo_id, "upiId": "testfarmer@okaxis", **over})
        assert r.status_code == 200, r.text
        return r.json()


async def staff_login(api: "Api", c: httpx.AsyncClient, phone: str, fpo_id, role: str = "fpo_admin"):
    from app.models import User
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role, u.fpoId = role, fpo_id
    await u.save()
    return u


async def dispatch(buyer: httpx.AsyncClient, staff: httpx.AsyncClient, load_id: str, weighed: dict | None = None):
    """Walk a load through the real endpoints: buyer confirms → FPO books a truck → FPO weighs at pickup.
    `weighed` defaults to exactly the planned kg per grade."""
    from beanie import PydanticObjectId

    from app.models import Shipment
    r = await buyer.post(f"/api/v1/loads/{load_id}/confirm")
    assert r.status_code == 200, r.text
    r = await staff.post(f"/api/v1/fpo/shipments/{load_id}/book",
                         json={"vehicleNo": "AP03TX1234", "driverPhone": "+919800000001"})
    assert r.status_code == 200, r.text
    if weighed is None:
        s = await Shipment.get(PydanticObjectId(load_id))
        weighed = {}
        for i in s.items:
            weighed[i.grade] = weighed.get(i.grade, 0) + int(round(i.kg))
    r = await staff.post(f"/api/v1/shipments/{load_id}/status", json={"status": "picked_up", "weighedKg": weighed})
    assert r.status_code == 200, r.text
    return r.json()
