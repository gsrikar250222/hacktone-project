"""Feature 5: FPO financial dashboard. Every actual total is re-derived here from journals and payments."""
from datetime import timedelta

import pytest
from beanie import PydanticObjectId

from app.models import Fpo, GeoPoint, LedgerJournal, Payment, utcnow
from app.services.fpo_finance import _bucket

from .conftest import needs_mongo
from .flows import new_case, phone, settled_sale
from .helpers import Api, staff_login


def test_aging_buckets():
    assert [_bucket(d) for d in (-3, 0, 1, 7, 8, 30, 31, 400)] == ["not_due", "not_due", "1_7", "1_7", "8_30", "8_30",
                                                                    "over_30", "over_30"]


@pytest.fixture
def api():
    return Api()


@needs_mongo
async def test_finance_summary_matches_the_ledger_and_scopes_to_the_fpo(db, api):
    async with api.client() as f1, api.client() as f2, api.client() as staff, api.client() as other, api.client() as f3:
        paid = await settled_sale(api, f1, staff)                          # settled and money confirmed
        owed = await settled_sale(api, f2, staff, confirm_payment=False)   # settled, buyer has not paid
        # make one unpaid payment 10 days overdue
        p = owed["payments"][0]
        await Payment.get_pymongo_collection().update_one({"_id": p.id}, {"$set": {"dueAt": utcnow() - timedelta(days=10)}})
        # accepted only → estimate
        c3 = await new_case(api, f3)
        await f3.post(f"/api/v1/cases/{c3['id']}/plan")
        await f3.post(f"/api/v1/cases/{c3['id']}/plans/1/accept")

        r = await staff.get("/api/v1/fpo/finance/summary")
        assert r.status_code == 200, r.text
        s = r.json()
        fpo_id = (await f1.get("/api/v1/fpos")).json()[0]["id"]
        gross = net = transport = 0
        async for j in LedgerJournal.find({"fpoId": PydanticObjectId(fpo_id), "kind": "sale_settlement"}):
            gross += sum(ln.debitPaise for ln in j.lines if ln.account == "buyer_receivable")
            net += sum(ln.creditPaise - ln.debitPaise for ln in j.lines if ln.account == "farmer_payable")
            transport += sum(ln.creditPaise for ln in j.lines if ln.account == "transporter_payable")
        a = s["actual"]
        assert (a["salesGrossPaise"], a["farmerNetPaise"], a["transportPaise"]) == (gross, net, transport)
        assert a["receivedPaise"] == sum(x.receivedPaise for x in paid["payments"]) > 0
        assert a["settledLoads"] == len(paid["shipments"]) + len(owed["shipments"])
        assert a["kgSold"] == sum(int(x.kg) for x in paid["shipments"] + owed["shipments"])
        rec = s["receivables"]
        unpaid = sum(x.amountPaise for x in owed["payments"])
        assert rec["outstandingPaise"] == unpaid
        assert rec["aging"]["8_30"]["amountPaise"] == p.amountPaise and rec["overdue"][0]["daysOverdue"] >= 9
        assert rec["overdue"][0]["buyerName"]
        assert s["estimate"]["loads"] >= 1 and s["estimate"]["netPaise"] > 0 and "not money" in s["estimate"]["label"]
        assert s["reconciliation"]["ok"] and s["reconciliation"]["trialBalanceZero"]
        assert s["byCrop"][0]["crop"] == "Tomato" and s["byCrop"][0]["grossPaise"] == gross
        assert sum(m["grossPaise"] for m in s["monthly"]) == gross
        assert any(b["outstandingPaise"] for b in s["byBuyer"])
        # a period before anything happened is empty, not invented
        empty = (await staff.get("/api/v1/fpo/finance/summary?from=2020-01-01&to=2020-01-31")).json()
        assert empty["actual"]["salesGrossPaise"] == 0 and empty["actual"]["avgPricePerKgPaise"] is None
        assert (await staff.get("/api/v1/fpo/finance/summary?from=2026-12-31&to=2026-01-01")).status_code == 422
        # CSV export: admin only, every journal line, formula-safe
        csv = await staff.get("/api/v1/fpo/finance/export.csv")
        assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
        n_lines = sum(len(j.lines) for j in await LedgerJournal.find({"fpoId": PydanticObjectId(fpo_id)}).to_list())
        assert len(csv.text.strip().splitlines()) == n_lines + 1
        # another FPO sees zeros; farmers and buyers are refused
        far = await Fpo(name="Other FPO (test)", district="Chittoor", location=GeoPoint.of(13.2, 79.1)).insert()
        await staff_login(api, other, phone("+91975"), far.id, role="fpo_staff")
        o = (await other.get("/api/v1/fpo/finance/summary")).json()
        assert o["actual"]["salesGrossPaise"] == 0 and o["receivables"]["outstandingPaise"] == 0
        assert (await other.get(f"/api/v1/fpo/finance/summary?fpoId={fpo_id}")).json()["actual"]["salesGrossPaise"] == 0
        assert (await other.get("/api/v1/fpo/finance/export.csv")).status_code == 403  # staff, not admin
        assert (await f1.get("/api/v1/fpo/finance/summary")).status_code == 403


@needs_mongo
async def test_receipt_reversal_lowers_received_and_reopens_the_receivable(db, api):
    async with api.client() as f1, api.client() as staff:
        sale = await settled_sale(api, f1, staff)
        before = (await staff.get("/api/v1/fpo/finance/summary")).json()
        pay = sale["payments"][0]
        r = await staff.post(f"/api/v1/fpo/ledger/journals/{pay.receiptJournalId}/reverse", json={"reason": "bounced UPI"})
        assert r.status_code == 200, r.text
        after = (await staff.get("/api/v1/fpo/finance/summary")).json()
        assert after["actual"]["receivedPaise"] == before["actual"]["receivedPaise"] - pay.amountPaise
        assert after["receivables"]["outstandingPaise"] == before["receivables"]["outstandingPaise"] + pay.amountPaise
        assert after["actual"]["salesGrossPaise"] == before["actual"]["salesGrossPaise"]  # the sale itself stands
        assert after["reconciliation"]["ok"]
