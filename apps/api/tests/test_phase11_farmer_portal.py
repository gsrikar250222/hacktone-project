"""Voice + photo farmer portal (P0): extraction that never invents, confirmed listings with details and tagged
photos, the farmer's private minimum price, FPO approve / correct / reject, and location privacy for buyers."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, Notification, RescueCase, RescuePlan, User
from app.services.extract import extract

from .conftest import needs_mongo
from .helpers import Api, staff_login

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
LOT = {"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled", "hoursLeft": 36,
       "grade": {"A": 50, "B": 30, "C": 20}}


# ── extraction (pure) ──
def test_registration_extraction_telugu_and_english():
    r = extract("registration", "Naa peru Ramesh. Maa ooru Madanapalle, Annamayya jilla.")
    assert {k: v["value"] for k, v in r["fields"].items()} == {"name": "Ramesh", "village": "Madanapalle",
                                                               "district": "Annamayya"}
    assert r["missing"] == []
    r = extract("registration", "నా పేరు రమేష్. మా ఊరు మదనపల్లె")
    assert r["fields"]["name"]["value"] == "రమేష్" and r["fields"]["village"]["value"] == "మదనపల్లె"
    assert r["missing"] == ["district"] and r["prompts"][0]["te"] == "ఏ జిల్లా?"


def test_listing_extraction_fills_what_was_said_with_evidence():
    t = ("I have 1200 kg tomatoes, buyer cancelled. Harvested yesterday, ready for pickup today. In crates. "
         "Expect 12 rupees per kg, at least 8 rupees per kg.")
    r = extract("listing", t)
    f = {k: v["value"] for k, v in r["fields"].items()}
    assert f["crop"] == "Tomato" and f["qtyKg"] == 1200 and f["reason"] == "buyer_cancelled"
    assert f["packaging"] == "crates" and f["expectedPricePerKg"] == 12 and f["minPricePerKg"] == 8
    assert f["harvestDate"] < f["readyFrom"]
    assert all(v["evidence"].lower() in t.lower() for v in r["fields"].values())
    assert extract("listing", "2 టన్నుల టమాటా ఉంది, ధర పడిపోయింది")["fields"]["qtyKg"]["value"] == 2000
    assert extract("listing", "rendu tannulu tamata")["fields"]["qtyKg"]["value"] == 2000


def test_listing_extraction_never_invents():
    r = extract("listing", "I have some tomatoes, please help")
    assert set(r["fields"]) == {"crop"}
    assert r["missing"] == ["qtyKg", "reason"]
    for k in ("expectedPricePerKg", "minPricePerKg", "harvestDate", "readyFrom", "qtyKg"):
        assert k not in r["fields"]
    assert extract("listing", "")["fields"] == {}


@pytest.fixture
def api():
    return Api()


async def _farmer(api, c, phone):
    fpo = (await c.get("/api/v1/fpos")).json()[0]
    await api.farmer(c, phone, fpo["id"])
    return fpo


@needs_mongo
async def test_extract_endpoint(db, api):
    async with api.client() as c, api.client() as anon:
        await _farmer(api, c, "+919822200001")
        r = await c.post("/api/v1/extract", json={"form": "listing", "transcript": "1000 kilolu tamata, rattu ayindi"})
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["provider"] == "rules-v1" and b["missing"] == []
        assert b["fields"]["qtyKg"] == {"value": 1000, "evidence": "1000 kilolu"}
        assert (await c.post("/api/v1/extract", json={"form": "listing", "transcript": "  "})).status_code == 422
        assert (await c.post("/api/v1/extract", json={"form": "listing", "voiceToken": "nope"})).status_code == 422
        assert (await anon.post("/api/v1/extract", json={"form": "listing", "transcript": "x"})).status_code == 401


@needs_mongo
async def test_listing_needs_confirmation_and_keeps_details_and_tagged_photos(db, api):
    async with api.client() as c:
        await _farmer(api, c, "+919822200011")
        assert (await c.post("/api/v1/cases", json={**LOT, "confirmed": False})).status_code == 422
        toks = []
        for kind in ("full_lot", "scale"):
            r = await c.post("/api/v1/uploads/photo", files={"file": ("p.jpg", JPEG, "image/jpeg")}, data={"kind": kind})
            assert r.status_code == 201, r.text
            toks.append(r.json()["token"])
        assert (await c.post("/api/v1/uploads/photo", files={"file": ("p.jpg", JPEG, "image/jpeg")},
                             data={"kind": "selfie"})).status_code == 422
        assert (await c.post("/api/v1/cases", json={**LOT, "photoTokens": ["x"] * 7})).status_code == 422
        r = await c.post("/api/v1/cases", json={
            **LOT, "photoTokens": toks, "variety": "Hybrid 1", "harvestDate": "2026-12-14", "readyFrom": "2026-12-15",
            "packaging": "crates", "expectedPricePerKg": 12, "minPricePerKg": 6, "notes": "Firm fruit",
            "extraction": {"provider": "rules-v1", "fields": {"qtyKg": {"evidence": "1000 kg", "editedByFarmer": False,
                                                                        "junk": "x" * 500}}}})
        assert r.status_code == 201, r.text
        case = r.json()
        assert case["variety"] == "Hybrid 1" and case["packaging"] == "crates" and case["minPricePerKg"] == 6
        assert case["confirmedAt"] and case["verification"]["status"] == "pending"
        assert [p["kind"] for p in case["photoMeta"]] == ["full_lot", "scale"] and len(case["photos"]) == 2
        assert case["extraction"]["fields"]["qtyKg"] == {"evidence": "1000 kg", "editedByFarmer": False}
        assert (await c.post("/api/v1/cases", json={**LOT, "harvestDate": "14-12-2026"})).status_code == 422


@needs_mongo
async def test_minimum_price_is_a_floor_and_stays_private(db, api):
    async with api.client() as farmer, api.client() as buyer:
        await _farmer(api, farmer, "+919822200021")
        case = (await farmer.post("/api/v1/cases", json={**LOT, "minPricePerKg": 999})).json()
        r = await farmer.post(f"/api/v1/cases/{case['id']}/plan")
        assert r.status_code == 201, r.text
        plan = r.json()
        assert not plan["feasible"] and plan["lines"] == []
        assert any("minimum price" in x["reason"] for x in plan["rejected"])
        # a lower floor still lets buyers in, and every price used is at or above it
        ok = (await farmer.post("/api/v1/cases", json={**LOT, "minPricePerKg": 4})).json()
        p2 = (await farmer.post(f"/api/v1/cases/{ok['id']}/plan")).json()
        assert all(i["price"] >= 4 for ln in p2["lines"] for i in ln["items"])
        # buyers never see it, and see only an approximate pin before confirming a load
        await api.login(buyer, "+919822200022")
        u = await User.find_one(User.phone == "+919822200022")
        u.role = "buyer"
        await u.save()
        b = await Buyer.find_one({})
        b.userId = u.id
        await b.save()
        r = await buyer.get("/api/v1/surplus?radiusKm=300")
        assert r.status_code == 200 and "minPricePerKg" not in r.text and "expectedPricePerKg" not in r.text
        lot = next(x for x in r.json() if x["caseId"] == ok["id"])
        assert lot["locationApproximate"] is True and lot["lat"] == round(lot["lat"], 2)
        m = await buyer.get("/api/v1/map/nearby?lat=13.55&lng=78.5&radiusKm=300")
        assert "minPricePerKg" not in m.text


@needs_mongo
async def test_fpo_requests_correction_farmer_fixes_fpo_approves_or_rejects(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as other:
        fpo = await _farmer(api, farmer, "+919822200031")
        case = (await farmer.post("/api/v1/cases", json=LOT)).json()
        await staff_login(api, staff, "+919822200032", PydanticObjectId(fpo["id"]), role="fpo_staff")
        url = f"/api/v1/fpo/cases/{case['id']}/triage"
        assert (await staff.post(url, json={"decision": "request_correction", "fields": ["qtyKg"]})).status_code == 422
        assert (await staff.post(url, json={"decision": "request_correction", "reason": "Recount crates"})).status_code == 422
        r = await staff.post(url, json={"decision": "request_correction", "reason": "Recount the crates, photo shows fewer",
                                        "fields": ["qtyKg", "photos"]})
        assert r.status_code == 200, r.text
        assert r.json()["verification"]["status"] == "correction_requested"
        fu = await User.find_one(User.phone == "+919822200031")
        n = await Notification.find_one(Notification.userId == fu.id, Notification.type == "case.correction_requested")
        assert n is not None and "Recount" in n.body
        assert (await farmer.post(f"/api/v1/cases/{case['id']}/plan")).status_code == 409  # blocked until fixed

        patch = f"/api/v1/cases/{case['id']}"
        assert (await farmer.patch(patch, json={"qtyKg": 800})).status_code == 422          # not confirmed
        assert (await farmer.patch(patch, json={"qtyKg": 800, "crop": "Onion", "confirmed": True})).status_code == 422
        await api.farmer(other, "+919822200039", fpo["id"])
        assert (await other.patch(patch, json={"qtyKg": 800, "confirmed": True})).status_code == 404
        tok = (await farmer.post("/api/v1/uploads/photo", files={"file": ("p.jpg", JPEG, "image/jpeg")},
                                 data={"kind": "packaging"})).json()["token"]
        r = await farmer.patch(patch, json={"qtyKg": 800, "photoTokens": [tok], "confirmed": True})
        assert r.status_code == 200, r.text
        assert r.json()["qtyKg"] == 800 and r.json()["verification"]["status"] == "pending"
        assert r.json()["needsFpoAttention"] == "Farmer sent corrections" and len(r.json()["photoMeta"]) == 1
        assert (await farmer.patch(patch, json={"qtyKg": 700, "confirmed": True})).status_code == 409

        r = await staff.post(url, json={"decision": "approve", "weighedKg": 790})
        assert r.status_code == 200 and r.json()["verification"]["status"] == "approved"
        assert (await farmer.post(f"/api/v1/cases/{case['id']}/plan")).status_code == 201

        second = (await farmer.post("/api/v1/cases", json=LOT)).json()
        r = await staff.post(f"/api/v1/fpo/cases/{second['id']}/triage",
                             json={"decision": "reject", "reason": "Lot was already sold at the mandi"})
        assert r.status_code == 200 and r.json()["status"] == "cancelled"
        assert r.json()["verification"]["status"] == "rejected"
        assert await Notification.find_one(Notification.userId == fu.id, Notification.type == "case.rejected")
        rc = await RescueCase.get(PydanticObjectId(second["id"]))
        assert rc.verification.by is not None
        assert await RescuePlan.find_one(RescuePlan.caseId == rc.id) is None
