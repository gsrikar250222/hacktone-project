"""Buyer surplus search filters, and photo proof at the FPO weigh step."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, OrgBuyerLink, Shipment

from .conftest import needs_mongo
from .helpers import Api, staff_login

pytestmark = needs_mongo
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture
def api():
    return Api()


async def _case(farmer, qty, grade, hours):
    r = await farmer.post("/api/v1/cases", json={"confirmed": True, "crop": "Tomato", "qtyKg": qty, "reason": "price_crash",
                                                 "hoursLeft": hours, "grade": grade})
    assert r.status_code == 201, r.text
    return r.json()


async def test_surplus_filters_by_quantity_grade_and_sorts(db, api):
    async with api.client() as farmer, api.client() as buyer:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        await api.farmer(farmer, "+919844400001", fpo["id"])
        small = await _case(farmer, 400, {"A": 80, "B": 20, "C": 0}, 40)
        big = await _case(farmer, 5000, {"A": 10, "B": 30, "C": 60}, 20)
        await api.login(buyer, "+919844400002")
        r = await buyer.post("/api/v1/me/onboarding/buyer", json={
            "name": "Anil", "businessName": "Filter Test Foods", "type": "processor", "location": {"lat": 13.6, "lng": 78.6},
            "city": "Madanapalle", "acceptedCrops": ["Tomato"], "acceptedGrades": ["A", "B", "C"]})
        assert r.status_code == 200, r.text

        def ids(rows):
            return [x["caseId"] for x in rows if x["caseId"] in (small["id"], big["id"])]

        assert set(ids((await buyer.get("/api/v1/surplus")).json())) == {small["id"], big["id"]}
        assert ids((await buyer.get("/api/v1/surplus?minKg=1000")).json()) == [big["id"]]
        assert ids((await buyer.get("/api/v1/surplus?maxKg=1000")).json()) == [small["id"]]
        assert ids((await buyer.get("/api/v1/surplus?grade=A&minGradePct=50")).json()) == [small["id"]]
        assert ids((await buyer.get("/api/v1/surplus?grade=C")).json()) == [big["id"]]
        assert ids((await buyer.get("/api/v1/surplus?sort=urgency")).json()) == [big["id"], small["id"]]
        assert ids((await buyer.get("/api/v1/surplus?sort=qty")).json()) == [big["id"], small["id"]]
        assert (await buyer.get("/api/v1/surplus?grade=D")).status_code == 422
        assert (await buyer.get("/api/v1/surplus?sort=price")).status_code == 422


async def test_pickup_photo_is_uploaded_per_load_and_shown(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as buyer, api.client() as other_staff:
        fpo = (await farmer.get("/api/v1/fpos")).json()[0]
        await api.farmer(farmer, "+919844400011", fpo["id"])
        case = await _case(farmer, 1000, {"A": 50, "B": 30, "C": 20}, 36)
        await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        assert (await farmer.post(f"/api/v1/cases/{case['id']}/plans/1/accept")).status_code == 200
        await staff_login(api, staff, "+919844400012", PydanticObjectId(fpo["id"]), role="fpo_staff")
        load = max((await staff.get(f"/api/v1/fpo/shipments?caseId={case['id']}")).json(), key=lambda r: r["kg"])
        await api.login(buyer, "+919844400013")
        from app.models import User
        u = await User.find_one(User.phone == "+919844400013")
        u.role = "buyer"
        await u.save()
        b = await Buyer.get(PydanticObjectId(load["buyerId"]))
        b.userId = u.id
        await b.save()
        assert (await buyer.post(f"/api/v1/loads/{load['id']}/confirm")).status_code == 200
        await staff.post(f"/api/v1/fpo/shipments/{load['id']}/book",
                         json={"vehicleNo": "AP03TX2222", "driverPhone": "+919800000022"})

        # staff of another FPO can't upload to this load
        other_fpo = PydanticObjectId()
        await staff_login(api, other_staff, "+919844400014", other_fpo, role="fpo_staff")
        r = await other_staff.post(f"/api/v1/shipments/{load['id']}/pickup-photos",
                                   files={"file": ("p.jpg", JPEG, "image/jpeg")})
        assert r.status_code == 404
        r = await staff.post(f"/api/v1/shipments/{load['id']}/pickup-photos", files={"file": ("p.jpg", JPEG, "image/jpeg")})
        assert r.status_code == 201, r.text
        key = r.json()["key"]
        assert key.startswith(f"pickups/{load['id']}/")
        # a key from anywhere else is refused
        r = await staff.post(f"/api/v1/shipments/{load['id']}/status",
                             json={"status": "picked_up", "weighedKg": load["plannedKg"], "photos": ["uploads/x/photo/y.jpg"]})
        assert r.status_code == 422
        r = await staff.post(f"/api/v1/shipments/{load['id']}/status",
                             json={"status": "picked_up", "weighedKg": load["plannedKg"], "photos": [key]})
        assert r.status_code == 200, r.text
        assert len(r.json()["pickupPhotos"]) == 1 and r.json()["pickupPhotos"][0].startswith("http")
        s = await Shipment.get(PydanticObjectId(load["id"]))
        assert s.pickupPhotos == [key]
        # the buyer sees the weigh photo on the load
        loads = (await buyer.get("/api/v1/loads")).json()
        assert len(next(x for x in loads if x["id"] == load["id"])["pickupPhotos"]) == 1
        # too late to add more
        r = await staff.post(f"/api/v1/shipments/{load['id']}/pickup-photos", files={"file": ("p.jpg", JPEG, "image/jpeg")})
        assert r.status_code == 409
        assert await OrgBuyerLink.find_one(OrgBuyerLink.buyerId == b.id) is not None
