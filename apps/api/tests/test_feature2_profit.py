"""Feature 2: farm expense and profit calculator. Actual money from the ledger only; estimates labelled."""
import datetime as dt

import pytest
from beanie import PydanticObjectId

from app.models import AuditLog, FarmExpense, LedgerJournal

from .conftest import needs_mongo
from .flows import new_case, phone, settled_sale
from .helpers import Api

pytestmark = needs_mongo
TODAY = dt.date.today().isoformat()


@pytest.fixture
def api():
    return Api()


async def test_expense_crud_validation_idempotency_and_isolation(db, api):
    async with api.client() as farmer, api.client() as other, api.client() as anon:
        case = await new_case(api, farmer)
        e = {"category": "seed", "amountPaise": 250000, "spentOn": TODAY, "caseId": case["id"], "clientId": "offline-0001"}
        r = await farmer.post("/api/v1/farm/expenses", json=e)
        assert r.status_code == 201, r.text
        first = r.json()
        assert first["crop"] == "Tomato" and first["caseNo"] == case["caseNo"]
        # the offline queue retries: same clientId → same record, nothing doubled
        again = await farmer.post("/api/v1/farm/expenses", json=e)
        assert again.json()["id"] == first["id"]
        assert await FarmExpense.find({"clientId": "offline-0001"}).count() == 1
        # validation
        for bad in ({**e, "clientId": None, "amountPaise": 0}, {**e, "clientId": None, "spentOn": "2999-01-01"},
                    {**e, "clientId": None, "spentOn": "2026-02-30"}, {**e, "clientId": None, "category": "bribe"},
                    {"category": "seed", "amountPaise": 100, "spentOn": TODAY},
                    {**e, "clientId": None, "crop": "Onion"}):
            assert (await farmer.post("/api/v1/farm/expenses", json=bad)).status_code == 422, bad
        r = await farmer.post("/api/v1/farm/expenses", json={"crop": "Tomato", "category": "labour", "amountPaise": 90000,
                                                             "spentOn": TODAY, "note": "picking, 3 people"})
        labour = r.json()
        rows = (await farmer.get("/api/v1/farm/expenses")).json()
        assert {x["id"] for x in rows} == {first["id"], labour["id"]}
        r = await farmer.patch(f"/api/v1/farm/expenses/{labour['id']}", json={"amountPaise": 95000})
        assert r.status_code == 200 and r.json()["amountPaise"] == 95000, r.text
        assert (await farmer.patch(f"/api/v1/farm/expenses/{first['id']}", json={"crop": "Onion"})).status_code == 422
        # another farmer can neither see nor touch it; FPO-less anon is refused
        await api.farmer(other, phone(), None)
        assert (await other.get("/api/v1/farm/expenses")).json() == []
        assert (await other.patch(f"/api/v1/farm/expenses/{labour['id']}", json={"amountPaise": 1})).status_code == 404
        assert (await other.delete(f"/api/v1/farm/expenses/{labour['id']}")).status_code == 404
        assert (await other.post("/api/v1/farm/expenses", json={**e, "clientId": None})).status_code == 404  # not its lot
        assert (await anon.get("/api/v1/farm/expenses")).status_code == 401
        # soft delete, audited
        assert (await farmer.delete(f"/api/v1/farm/expenses/{labour['id']}")).status_code == 204
        assert labour["id"] not in {x["id"] for x in (await farmer.get("/api/v1/farm/expenses")).json()}
        assert (await FarmExpense.get(PydanticObjectId(labour["id"]))).deletedAt is not None
        assert await AuditLog.find({"entity": "farm_expenses", "action": "expense.deleted"}).count() == 1


async def test_profit_uses_ledger_actuals_and_labels_estimates(db, api):
    async with api.client() as farmer, api.client() as staff:
        sale = await settled_sale(api, farmer, staff)
        case = sale["case"]
        # a second lot: accepted but not delivered → estimate only
        second = await new_case(api, farmer, onboard=False)
        await farmer.post(f"/api/v1/cases/{second['id']}/plan")
        await farmer.post(f"/api/v1/cases/{second['id']}/plans/1/accept")
        await farmer.post("/api/v1/farm/expenses", json={"category": "fertilizer", "amountPaise": 300000, "spentOn": TODAY,
                                                         "caseId": case["id"]})
        await farmer.post("/api/v1/farm/expenses", json={"category": "labour", "amountPaise": 100000, "spentOn": TODAY,
                                                         "crop": "Tomato"})
        p = (await farmer.get("/api/v1/farm/profit")).json()
        a, est = p["actual"], p["estimate"]
        # actual numbers equal the ledger, independently summed here
        net = gross = 0
        async for j in LedgerJournal.find({"caseId": PydanticObjectId(case["id"]), "kind": "sale_settlement"}):
            gross += sum(ln.debitPaise for ln in j.lines if ln.account == "buyer_receivable")
            net += sum(ln.creditPaise - ln.debitPaise for ln in j.lines if ln.account == "farmer_payable")
        assert a["settledNetPaise"] == net > 0 and a["salesGrossPaise"] == gross
        assert a["receivedPaise"] == sum(x.receivedPaise for x in sale["payments"]) == gross
        assert a["stillOwedPaise"] == 0
        assert a["expensesPaise"] == 400000 and a["profitPaise"] == net - 400000
        assert a["soldKg"] == sum(int(s.kg) for s in sale["shipments"])
        assert a["breakEvenPerKgPaise"] == round(400000 / a["soldKg"])
        assert "Actual" in a["label"] and "Estimate" in est["label"] and "Not money received" in est["label"]
        assert est["loads"] >= 1 and est["netPaise"] > 0  # the second lot is never counted as actual
        row = next(r for r in p["cases"] if r["caseId"] == case["id"])
        assert row["expensesPaise"] == 300000 and row["profitPaise"] == row["settledNetPaise"] - 300000
        assert next(r for r in p["cases"] if r["caseId"] == second["id"])["settledNetPaise"] == 0
        assert [c["category"] for c in p["expensesByCategory"]] == ["fertilizer", "labour"]
        # filters
        assert (await farmer.get("/api/v1/farm/profit?crop=Onion")).json()["actual"]["settledNetPaise"] == 0
        assert (await farmer.get("/api/v1/farm/profit?from=2026-12-31&to=2026-01-01")).status_code == 422
        # staff are not farmers
        assert (await staff.get("/api/v1/farm/profit")).status_code == 403


async def test_profit_with_no_sales_and_no_costs_is_empty_not_invented(db, api):
    async with api.client() as farmer:
        await api.farmer(farmer, phone(), None)
        p = (await farmer.get("/api/v1/farm/profit")).json()
        assert p["actual"]["settledNetPaise"] == 0 and p["actual"]["soldKg"] == 0
        assert p["actual"]["netPerKgPaise"] is None and p["actual"]["breakEvenPerKgPaise"] is None
        assert p["estimate"]["netPaise"] == 0 and p["cases"] == [] and p["expenseCount"] == 0
