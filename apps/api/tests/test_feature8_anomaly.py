"""Feature 8: fraud and anomaly detection. Explainable flags for review; never an automatic penalty."""
from datetime import timedelta

import pytest
from beanie import PydanticObjectId

from app.models import AnomalyFlag, Buyer, BuyerOffer, Farmer, GradePrices, OrgBuyerLink, RescueCase, utcnow
from app.services import plans as plan_svc
from app.services.anomaly import modified_z, price_outliers

from .conftest import needs_mongo
from .flows import new_case, phone
from .helpers import Api, staff_login


def test_modified_z_is_robust_and_needs_enough_peers():
    assert modified_z(10, [9, 10, 11]) is None  # too few peers
    peers = [10, 10.5, 9.5, 10, 11, 9]
    assert abs(modified_z(10, peers)) < 1
    assert modified_z(40, peers) > 3.5 and modified_z(1, peers) < -3.5
    assert modified_z(10, [10] * 6) is None and modified_z(12, [10] * 6) == float("inf")


def test_price_outliers_explain_direction_and_ignore_own_offer():
    peers = {("Tomato", "A"): [{"offerId": f"p{i}", "price": p} for i, p in enumerate([10, 11, 9, 10, 12, 10])]}
    peers[("Tomato", "A")].append({"offerId": "x", "price": 60})
    out = price_outliers([{"id": "x", "buyerId": "b", "buyerName": "Bait Traders", "crop": "Tomato",
                           "prices": {"A": 60, "B": None}}], peers)
    assert len(out) == 1 and out[0]["rule"] == "offer_price_outlier" and "above" in out[0]["title"]
    assert out[0]["evidence"]["medianPeer"] == 10 and out[0]["evidence"]["peers"] == 6 and "bait" in out[0]["explanation"]
    assert price_outliers([{"id": "p0", "buyerId": "b", "buyerName": "n", "crop": "Tomato", "prices": {"A": 10}}], peers) == []


@pytest.fixture
def api():
    return Api()


@needs_mongo
async def test_scan_flags_for_review_and_never_penalises(db, api):
    async with api.client() as farmer, api.client() as staff, api.client() as admin, api.client() as outsider:
        fpo_id = (await farmer.get("/api/v1/fpos")).json()[0]["id"]
        now = utcnow()
        demo = await Buyer.find({"isDemo": True}).to_list()
        # peers: ordinary Tomato A prices; then one verified buyer posts a bait price
        for i, b in enumerate(demo[:6]):
            await BuyerOffer(buyerId=b.id, crop="Tomato", pricesPerKg=GradePrices(A=10 + (i % 3) * 0.5), capacityKg=500,
                             remainingKg=500, validFrom=now, validUntil=now + timedelta(hours=24)).insert()
        bait_buyer = demo[0]
        bait = await BuyerOffer(buyerId=bait_buyer.id, crop="Tomato", pricesPerKg=GradePrices(A=95), capacityKg=300,
                                remainingKg=300, validFrom=now, validUntil=now + timedelta(hours=24)).insert()
        # one farmer: duplicate listing + two overstated lots
        a = await new_case(api, farmer, qtyKg=1000)
        b = await new_case(api, farmer, onboard=False, qtyKg=1020)
        for cid in (a["id"], b["id"]):
            await RescueCase.get_pymongo_collection().update_one({"_id": PydanticObjectId(cid)}, {"$set": {"qtyWeighedKg": 600}})

        await staff_login(api, staff, phone("+91977"), PydanticObjectId(fpo_id), role="fpo_staff")
        await staff_login(api, admin, phone("+91978"), PydanticObjectId(fpo_id), role="fpo_admin")
        link_before = [lk.model_dump(exclude={"updatedAt"}) for lk in await OrgBuyerLink.find_all().to_list()]
        buyers_before = {str(x.id): (x.status, x.verified) for x in await Buyer.find_all().to_list()}
        farmer_before = (await Farmer.find_one({"userId": {"$ne": None}, "village": "Madanapalle"})).membershipStatus
        rc = await RescueCase.get(PydanticObjectId(a["id"]))
        cands_before, _ = await plan_svc.gather_candidates(rc)

        r = await staff.post("/api/v1/fpo/anomalies/scan")
        assert r.status_code == 200, r.text
        assert "never change plans" in r.json()["note"]
        flags = (await staff.get("/api/v1/fpo/anomalies")).json()["flags"]
        rules = {f["rule"]: f for f in flags}
        assert {"offer_price_outlier", "duplicate_listing", "quantity_overstated"} <= set(rules)
        bait_flag = next(f for f in flags if f["rule"] == "offer_price_outlier" and f["subjectId"] == str(bait.id))
        assert bait_flag["evidence"]["price"] == 95 and bait_flag["severity"] in ("medium", "high")
        assert sorted(rules["quantity_overstated"]["evidence"]["gapsPct"]) == [40.0, 41.2]
        assert rules["duplicate_listing"]["subjectId"] == b["id"]

        # rescanning updates, never duplicates
        n = await AnomalyFlag.count()
        await staff.post("/api/v1/fpo/anomalies/scan")
        assert await AnomalyFlag.count() == n

        # staff may scan but only an admin records a decision; a note is required
        assert (await staff.post(f"/api/v1/fpo/anomalies/{bait_flag['id']}/review",
                                 json={"decision": "confirmed", "note": "called buyer"})).status_code == 403
        assert (await admin.post(f"/api/v1/fpo/anomalies/{bait_flag['id']}/review",
                                 json={"decision": "confirmed", "note": ""})).status_code == 422
        r = await admin.post(f"/api/v1/fpo/anomalies/{bait_flag['id']}/review",
                             json={"decision": "confirmed", "note": "Buyer admits the price was a test"})
        assert r.json()["status"] == "confirmed"

        # NOTHING changed: links, reliability, buyer and farmer status, planner candidates, the offer itself
        assert [lk.model_dump(exclude={"updatedAt"}) for lk in await OrgBuyerLink.find_all().to_list()] == link_before
        assert {str(x.id): (x.status, x.verified) for x in await Buyer.find_all().to_list()} == buyers_before
        assert (await Farmer.find_one({"userId": {"$ne": None}, "village": "Madanapalle"})).membershipStatus == farmer_before
        cands_after, _ = await plan_svc.gather_candidates(await RescueCase.get(PydanticObjectId(a["id"])))
        assert cands_after == cands_before
        assert (await BuyerOffer.get(bait.id)).status == "open"
        # a reviewed flag keeps its decision through later scans
        await staff.post("/api/v1/fpo/anomalies/scan")
        assert (await AnomalyFlag.get(PydanticObjectId(bait_flag["id"]))).status == "confirmed"
        # when the pattern goes away the flag stays for history but is no longer active
        await RescueCase.get_pymongo_collection().update_one({"_id": PydanticObjectId(b["id"])}, {"$set": {"status": "cancelled"}})
        await staff.post("/api/v1/fpo/anomalies/scan")
        dup = await AnomalyFlag.find_one({"rule": "duplicate_listing"})
        assert dup.active is False and dup.status == "open"

        # tenancy and roles
        await api.login(outsider, phone("+91979"))
        assert (await outsider.get("/api/v1/fpo/anomalies")).status_code == 403
        assert (await farmer.post("/api/v1/fpo/anomalies/scan")).status_code == 403
        from app.models import Fpo, GeoPoint
        far = await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
        async with api.client() as other:
            await staff_login(api, other, phone("+91980"), far.id, role="fpo_admin")
            assert (await other.get("/api/v1/fpo/anomalies")).json()["flags"] == []
            assert (await other.post(f"/api/v1/fpo/anomalies/{bait_flag['id']}/review",
                                     json={"decision": "dismissed", "note": "not ours"})).status_code == 404


@needs_mongo
async def test_clean_fpo_scan_finds_nothing(db, api):
    async with api.client() as staff:
        from app.models import Fpo
        fpo = await Fpo.find_one({"isDemo": True})
        await staff_login(api, staff, phone("+91981"), fpo.id, role="fpo_staff")
        r = (await staff.post("/api/v1/fpo/anomalies/scan")).json()
        flags = (await staff.get("/api/v1/fpo/anomalies?status=all")).json()["flags"]
        assert r["found"] == len([f for f in flags if f["active"]])
        assert not [f for f in flags if f["rule"] == "ledger_mismatch"]  # seeded ledger reconciles
