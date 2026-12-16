"""Feature 4: multi-lot buyer cart. Buyer's own prices, capacity allocated rescue-first, lot-specific offers."""
import pytest
from beanie import PydanticObjectId

from app.models import Buyer, BuyerCart, BuyerOffer, Fpo, GeoPoint, OrgBuyerLink, RescueCase
from app.services.cart import CartLine, allocate, max_spend_paise

from .conftest import needs_mongo
from .flows import as_buyer, new_case
from .helpers import Api


def test_allocation_is_rescue_first_and_never_exceeds_capacity_or_requests():
    lines = [CartLine("a", "HR-1", 800, 30, 10), CartLine("b", "HR-2", 500, 6, 80), CartLine("c", "HR-3", 400, 6, 20),
             CartLine("d", "HR-4", 300, None, 1)]
    out = allocate(lines, 1000)
    assert [r["caseId"] for r in out] == ["c", "b", "a", "d"]  # soonest spoilage, then nearest; unknown last
    assert [r["allocatedKg"] for r in out] == [400, 500, 100, 0]
    assert sum(r["allocatedKg"] for r in out) == 1000
    assert out[2]["reason"].startswith("Partly") and out[3]["reason"].startswith("Your total capacity is used up")
    assert all(r["allocatedKg"] <= r["requestedKg"] for r in out)
    assert [r["allocatedKg"] for r in allocate(lines, None)] == [400, 500, 800, 300]  # no cap → everything asked
    # optimality for one capacity: no swap of kg between an earlier and a later line can raise urgency-weighted kg
    w = {r["caseId"]: 1 / (r["hoursLeft"] or 1e9) for r in out}
    assert sum(w[r["caseId"]] * r["allocatedKg"] for r in out) >= sum(w[x] * k for x, k in (("a", 800), ("d", 200)))


def test_max_spend_uses_only_the_buyers_prices_and_grade_split():
    assert max_spend_paise({"A": 12.5, "B": None, "C": 4}, {"A": 50, "B": 30, "C": 20}, 1000) == 625000 + 80000
    assert max_spend_paise({"A": 12}, None, 100) == 0  # ungraded lot counted as C; buyer priced no C
    assert max_spend_paise({"A": 12}, {"A": 100, "B": 0, "C": 0}, 0) == 0


@pytest.fixture
def api():
    return Api()


@needs_mongo
async def test_cart_checkout_creates_lot_specific_offers_used_only_for_their_lot(db, api):
    async with api.client() as f1, api.client() as f2, api.client() as f3, api.client() as buyer, api.client() as other:
        lot1 = await new_case(api, f1, hoursLeft=20)
        lot2 = await new_case(api, f2, hoursLeft=40, qtyKg=600)
        lot3 = await new_case(api, f3, hoursLeft=30)  # not in the cart
        demo = await Buyer.find_one({"isDemo": True, "acceptedCrops": "Tomato"})
        await as_buyer(api, buyer, demo.id)
        prices = {"A": 30, "B": 25, "C": 20}  # the buyer's own, deliberately high
        assert (await buyer.get("/api/v1/buyer/cart")).json()["items"] == []
        r = await buyer.put(f"/api/v1/buyer/cart/items/{lot1['id']}", json={"pricesPerKg": prices, "maxKg": 700})
        assert r.status_code == 200, r.text
        await buyer.put(f"/api/v1/buyer/cart/items/{lot2['id']}", json={"pricesPerKg": prices, "maxKg": 600})
        assert (await buyer.put(f"/api/v1/buyer/cart/items/{lot2['id']}", json={"pricesPerKg": prices, "maxKg": 601})).status_code == 422
        assert (await buyer.put(f"/api/v1/buyer/cart/items/{lot2['id']}", json={"pricesPerKg": {}, "maxKg": 10})).status_code == 422
        r = await buyer.put("/api/v1/buyer/cart/capacity", json={"totalCapacityKg": 1000})
        v = r.json()
        rows = {x["caseNo"]: x for x in v["items"]}
        assert rows[lot1["caseNo"]]["rank"] == 1 and rows[lot1["caseNo"]]["allocatedKg"] == 700  # spoils first
        assert rows[lot2["caseNo"]]["allocatedKg"] == 300 and rows[lot2["caseNo"]]["allocationNote"].startswith("Partly")
        assert v["totals"]["allocatedKg"] == 1000 and v["totals"]["maxSpendPaise"] > 0
        assert "nothing is bought" in v["note"]

        r = await buyer.post("/api/v1/buyer/cart/checkout", json={"validHours": 6}, headers={"Idempotency-Key": "cart-checkout-1"})
        assert r.status_code == 200, r.text
        done = r.json()
        assert done["status"] == "checked_out" and len([x for x in done["result"] if x["offerId"]]) == 2
        offers = await BuyerOffer.find({"buyerId": demo.id, "targetCaseId": {"$ne": None}}).to_list()
        assert sorted(o.capacityKg for o in offers) == [300, 700]
        assert {str(o.targetCaseId) for o in offers} == {lot1["id"], lot2["id"]}
        # replayed checkout (same key) does not create more offers; a fresh checkout finds an empty cart
        again = await buyer.post("/api/v1/buyer/cart/checkout", json={"validHours": 6}, headers={"Idempotency-Key": "cart-checkout-1"})
        assert again.status_code == 200 and again.headers.get("Idempotent-Replayed")
        assert (await buyer.post("/api/v1/buyer/cart/checkout", json={})).status_code == 409
        assert await BuyerOffer.find({"targetCaseId": {"$ne": None}}).count() == 2
        assert len((await buyer.get("/api/v1/buyer/cart/history")).json()) == 1

        # lot 1 got a plan with the high-priced cart offer; lot 3 never sees it
        c1 = await RescueCase.get(PydanticObjectId(lot1["id"]))
        assert c1.activePlanId is not None
        r3 = (await f3.post(f"/api/v1/cases/{lot3['id']}/plan")).json()
        assert not {o["offerId"] for o in r3["inputsSnapshot"]["offers"]} & {str(o.id) for o in offers}
        r1 = (await f1.post(f"/api/v1/cases/{lot1['id']}/plan")).json()
        cart_offer = next(str(o.id) for o in offers if str(o.targetCaseId) == lot1["id"])
        assert cart_offer in {o["offerId"] for o in r1["inputsSnapshot"]["offers"]}
        assert r1["feasible"] and all(ln["kg"] <= 700 for ln in r1["lines"] if ln["offerId"] == cart_offer)

        # a lot of an FPO that has not verified this buyer, and a farmer acting as a buyer
        far = await Fpo(name="Far FPO (test)", district="Kurnool", location=GeoPoint.of(15.8, 78.0)).insert()
        lot_far = await new_case(api, other, fpo_id=str(far.id))
        r = await buyer.put(f"/api/v1/buyer/cart/items/{lot_far['id']}", json={"pricesPerKg": prices, "maxKg": 10})
        assert r.status_code == 409 and "not verified" in r.json()["detail"]
        assert (await f1.get("/api/v1/buyer/cart")).status_code == 403
        assert await OrgBuyerLink.find({"fpoId": far.id}).count() == 0
        assert await BuyerCart.find({"buyerId": demo.id}).count() == 2  # the sent one + a new empty one


@needs_mongo
async def test_cart_items_that_closed_are_skipped_with_a_reason(db, api):
    async with api.client() as f1, api.client() as buyer:
        lot = await new_case(api, f1)
        demo = await Buyer.find_one({"isDemo": True, "acceptedCrops": "Tomato"})
        await as_buyer(api, buyer, demo.id)
        await buyer.put(f"/api/v1/buyer/cart/items/{lot['id']}", json={"pricesPerKg": {"A": 10}, "maxKg": 100})
        await RescueCase.get_pymongo_collection().update_one({"_id": PydanticObjectId(lot["id"])}, {"$set": {"status": "cancelled"}})
        v = (await buyer.get("/api/v1/buyer/cart")).json()
        assert v["items"][0]["available"] is False and v["items"][0]["problem"] == "Lot is cancelled"
        assert v["items"][0]["allocatedKg"] == 0
        assert (await buyer.post("/api/v1/buyer/cart/checkout", json={})).status_code == 409
        assert (await buyer.delete(f"/api/v1/buyer/cart/items/{lot['id']}")).json()["items"] == []
        assert (await buyer.delete(f"/api/v1/buyer/cart/items/{lot['id']}")).status_code == 404
