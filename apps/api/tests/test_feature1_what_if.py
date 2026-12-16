"""Feature 1: DARE what-if simulator. Real inputs only, read-only, validated, explainable."""
import pytest
from beanie import PydanticObjectId

from app.engine import COSTS, TruckParams
from app.models import BuyerOffer, RescueCase, RescuePlan
from app.services import plans as plan_svc
from app.services.simulator import Scenario, apply

from .conftest import needs_mongo
from .helpers import Api, staff_login

LOT = {"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled", "hoursLeft": 36,
       "grade": {"A": 50, "B": 30, "C": 20}}


def _inp():
    cands = [{"id": "o1", "buyerId": "b1", "offerId": "o1", "name": "B1", "type": "retail",
              "location": {"lat": 13.6, "lng": 78.5}, "prices": {"A": 14, "B": 9}, "capacityKg": 500,
              "receiveHours": 1, "status": "confirmed", "expiresH": 5, "windowStartH": None, "windowEndH": 20},
             {"id": "o2", "buyerId": "b2", "offerId": "o2", "name": "B2", "type": "hotel",
              "location": {"lat": 13.7, "lng": 78.6}, "prices": {"A": 12, "C": 4}, "capacityKg": 800,
              "receiveHours": 1, "status": "confirmed", "expiresH": 48}]
    return {"solver": "cpsat", "settings": None, "qty": {}, "candidates": cands, "offers": [], "costs": COSTS,
            "trucks": TruckParams(), "distances": {"o1": 20, "o2": 30}, "methods": {}, "baseline": 5,
            "extra": {"quotes": [], "allow_estimates": True},
            "lot": {"crop": "Tomato", "qtyKg": 1000, "gradeSplit": {"A": 50, "B": 30, "C": 20},
                    "supply": {"A": 500, "B": 300, "C": 200}, "location": {"lat": 13.55, "lng": 78.5}, "hoursLeft": 36}}


def test_apply_never_adds_buyers_prices_or_kg():
    inp = _inp()
    out, notes = apply(inp, Scenario(waitHours=10, qtyKg=5000, minPricePerKg=10, excludeBuyerIds=["b2", "nope"]))
    assert inp["lot"]["hoursLeft"] == 36 and inp["candidates"][0].get("excluded") is None  # original untouched
    assert out["lot"]["hoursLeft"] == 26
    assert out["lot"]["qtyKg"] == 1000 and sum(out["lot"]["supply"].values()) == 1000  # capped at what is left
    assert any("Only 1000 kg" in n for n in notes) and any("nope" in n for n in notes)
    o1, o2 = out["candidates"]
    assert o1["excluded"].startswith("Offer expires") and o1["windowEndH"] == 10
    assert o2["excluded"] == "Drops out in this scenario"
    assert o1["prices"] == {"A": 14}  # floor removed grade B, never raised a price
    assert {c["buyerId"] for c in out["candidates"]} == {"b1", "b2"}
    assert out["extra"]["time_limit_s"] <= 3


def test_grade_split_must_sum_to_100():
    with pytest.raises(ValueError):
        Scenario(gradeSplit={"A": 80, "B": 30, "C": 0})


@pytest.fixture
def api():
    return Api()


@needs_mongo
async def test_what_if_matches_the_real_plan_and_saves_nothing(db, api):
    async with api.client() as c, api.client() as other, api.client() as staff:
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        await api.farmer(c, "+919811100001", fpo["id"])
        case = (await c.post("/api/v1/cases", json=LOT)).json()
        plan = (await c.post(f"/api/v1/cases/{case['id']}/plan")).json()
        offers_before = {str(o.id): o.remainingKg for o in await BuyerOffer.find_all().to_list()}
        n_plans = await RescuePlan.find(RescuePlan.caseId == PydanticObjectId(case["id"])).count()

        r = await c.post(f"/api/v1/cases/{case['id']}/what-if", json={"scenarios": [
            {"label": "Wait until spoiled", "waitHours": 40},
            {"label": "Sort better", "gradeSplit": {"A": 70, "B": 20, "C": 10}},
            {"qtyKg": 400}]})
        assert r.status_code == 200, r.text
        w = r.json()
        assert w["kind"] == "simulation" and "not forecast" in w["disclaimer"]
        # today's scenario equals the real plan, to the paise
        assert w["current"]["netPaise"] == round(plan["net"] * 100) and w["current"]["validated"]
        rows = {s["label"]: s for s in w["scenarios"]}
        assert rows["Wait until spoiled"]["result"]["soldKg"] == 0 and rows["Wait until spoiled"]["verdict"] == "worse"
        assert rows["Sort better"]["result"]["qtyKg"] == 1000
        assert rows["Sell only 400 kg"]["result"]["qtyKg"] == 400
        dropped = next(s for s in w["scenarios"] if s["label"].endswith("drops out"))
        assert dropped["deltaNetPaise"] <= 0 and dropped["why"]
        assert "Wait 12 hours" in rows
        for s in w["scenarios"]:
            assert s["result"]["validated"] is True
            # only buyers with a real open offer in the plan's own inputs can appear
            assert {ln["buyerId"] for ln in s["result"]["lines"]} <= {o["buyerId"] for o in plan["inputsSnapshot"]["offers"]}
        # read-only: no plan versions, no capacity moved, case unchanged
        assert await RescuePlan.find(RescuePlan.caseId == PydanticObjectId(case["id"])).count() == n_plans
        assert {str(o.id): o.remainingKg for o in await BuyerOffer.find_all().to_list()} == offers_before
        assert (await RescueCase.get(PydanticObjectId(case["id"]))).status == "plan_ready"

        # FPO staff of the lot's FPO may simulate; another farmer and a buyer may not
        await staff_login(api, staff, "+919811100002", PydanticObjectId(fpo["id"]), role="fpo_staff")
        assert (await staff.post(f"/api/v1/cases/{case['id']}/what-if", json={})).status_code == 200
        await api.farmer(other, "+919811100003", fpo["id"])
        assert (await other.post(f"/api/v1/cases/{case['id']}/what-if", json={})).status_code == 404
        bad = await c.post(f"/api/v1/cases/{case['id']}/what-if", json={"scenarios": [{"gradeSplit": {"A": 90, "B": 90, "C": 0}}]})
        assert bad.status_code == 422
        too_many = await c.post(f"/api/v1/cases/{case['id']}/what-if", json={"scenarios": [{"waitHours": 1}] * 7})
        assert too_many.status_code == 422


@needs_mongo
async def test_what_if_respects_planning_gates(db, api):
    async with api.client() as c:
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        await api.farmer(c, "+919811100011", fpo["id"])
        case = (await c.post("/api/v1/cases", json={**LOT, "grade": None})).json()
        r = await c.post(f"/api/v1/cases/{case['id']}/what-if", json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == "grade_missing"


@needs_mongo
async def test_planner_refactor_keeps_plans_identical(db, api):
    """compute_plan now goes through planning_inputs + run_engine; the stored plan must be unchanged in shape."""
    async with api.client() as c:
        fpo = (await c.get("/api/v1/fpos")).json()[0]
        await api.farmer(c, "+919811100021", fpo["id"])
        case = (await c.post("/api/v1/cases", json=LOT)).json()
        rc = await RescueCase.get(PydanticObjectId(case["id"]))
        a = await plan_svc.compute_plan(rc)
        inp = await plan_svc.planning_inputs(rc)
        b = plan_svc.run_engine(inp)
        assert a.netPaise == b["netPaise"] and a.validation["ok"] and b["validation"]["ok"]
        assert [ln.kg for ln in a.lines] == [ln["kg"] for ln in b["lines"]]
