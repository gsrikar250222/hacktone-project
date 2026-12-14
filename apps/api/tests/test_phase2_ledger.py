"""Phase 2: double-entry ledger in integer paise, payment confirmation, reversals, reconciliation, RBAC."""
import asyncio

import pytest

from app.models import Fpo, LedgerJournal, Payment, RescueCase, Shipment, User
from app.services import ledger
from app.services import plans as svc
from app.services.ledger import LedgerError
from app.services.settlement import settle_shipment, split_received

from .conftest import needs_mongo
from .helpers import Api

# ── Pure unit tests (no database) ─────────────────────────────────────────


def test_to_paise_is_exact_decimal_half_up():
    assert ledger.to_paise(0.1 + 0.2) == 30  # float 0.30000000000000004 → 30 paise
    assert ledger.to_paise("12.345") == 1235 and ledger.to_paise(12) == 1200 and ledger.to_paise(0.005) == 1
    assert sum(ledger.to_paise(0.1) for _ in range(1000)) == 10_000


def test_journals_must_balance_and_use_integer_paise():
    ln = ledger.line
    ledger.check_balanced([ln("buyer_receivable", "buyer:1", debit=100), ln("farmer_payable", "farmer:1", credit=100)])
    with pytest.raises(LedgerError):
        ledger.check_balanced([ln("buyer_receivable", "b", debit=100), ln("farmer_payable", "f", credit=99)])
    with pytest.raises(LedgerError):
        ledger.check_balanced([ln("buyer_receivable", "b", debit=100)])
    with pytest.raises(LedgerError):  # a line that is both debit and credit
        ledger.check_balanced([ln("buyer_receivable", "b", debit=5, credit=5), ln("farmer_payable", "f", debit=0, credit=0)])
    with pytest.raises(Exception):  # noqa: B017 — pydantic refuses non-integer paise
        ln("buyer_receivable", "b", debit=10.5)


def test_commission_only_on_uplift_never_on_gross():
    assert ledger.commission_paise(gross=100_000, transport=10_000, handling=5_000, mandi_value=60_000, bp=500) == 1_250
    assert ledger.commission_paise(gross=50_000, transport=10_000, handling=5_000, mandi_value=60_000, bp=500) == 0


def test_settlement_lines_when_truck_cost_exceeds_accepted_value():
    lines = ledger.settlement_lines(buyer_id="b", farmer_id="f", transporter="t", gross=1_000, transport=5_000, commission=0)
    assert ledger.check_balanced([x for x in lines if x.debitPaise or x.creditPaise]) == 5_000
    farmer = next(x for x in lines if x.account == "farmer_payable")
    assert farmer.debitPaise == 4_000  # the farmer owes the shortfall; nothing hidden


def test_split_received_adds_up_exactly():
    from app.models import PlanItem
    items = [PlanItem(grade="A", kg=333, price=10, gross=3330, transport=0, handling=0),
             PlanItem(grade="B", kg=333, price=9, gross=2997, transport=0, handling=0),
             PlanItem(grade="C", kg=334, price=5, gross=1670, transport=0, handling=0)]
    for r in (0, 1, 2, 500, 999, 1000, 5000):
        parts = split_received(items, r)
        assert sum(parts.values()) == min(r, 1000) and all(v >= 0 for v in parts.values())


# ── Database tests ────────────────────────────────────────────────────────


@pytest.fixture
def api():
    return Api()


async def _accepted_case():
    case = await RescueCase.find_one(RescueCase.caseNo == "HR-1041")
    _, ships = await svc.accept_plan(case, 1)
    return case, ships


async def _settle(ship: Shipment, kg: int | None = None):
    from app.services.tx import run_in_transaction
    accepted = split_received(ship.items, int(ship.kg if kg is None else kg))
    return await run_in_transaction(lambda s: settle_shipment(ship, accepted, reason="test", session=s))


async def _login(api, c, phone, role, fpo_id=None, buyer_name=None, farmer_id=None):
    from app.models import Buyer, Farmer
    await api.login(c, phone)
    u = await User.find_one(User.phone == phone)
    u.role, u.fpoId = role, fpo_id
    await u.save()
    if buyer_name:
        b = await Buyer.find_one(Buyer.businessName == buyer_name)
        b.userId = u.id
        await b.save()
    if farmer_id:
        f = await Farmer.get(farmer_id)
        f.userId = u.id
        await f.save()
    return u


@needs_mongo
async def test_settlement_posts_a_balanced_journal_and_reconciles(db):
    case, ships = await _accepted_case()
    ship = ships[0]
    pay = await _settle(ship)
    j = await LedgerJournal.get(pay.settlementJournalId)
    gross = sum(ledger.to_paise(i.price) * int(i.kg) for i in ship.items)
    transport = sum(ledger.to_paise(i.transport) for i in ship.items)
    acct = {ln.account: ln for ln in j.lines}
    assert acct["buyer_receivable"].debitPaise == gross == pay.amountPaise
    assert acct["farmer_payable"].creditPaise == gross - transport
    assert acct["transporter_payable"].creditPaise == transport
    assert "platform_commission" not in acct  # 0 until legal advice
    rec = await ledger.reconcile(case.fpoId)
    assert rec["ok"] and rec["trialBalanceZero"] and rec["journals"] == 1


@needs_mongo
async def test_commission_is_charged_on_uplift_when_enabled(db):
    fpo = await Fpo.find_one({"isDemo": True})
    fpo.settings.commissionBpOnUplift = 500
    await fpo.save()
    _, ships = await _accepted_case()
    pay = await _settle(ships[0])
    j = await LedgerJournal.get(pay.settlementJournalId)
    com = next(ln for ln in j.lines if ln.account == "platform_commission")
    assert com.creditPaise > 0
    assert ledger.check_balanced(j.lines) == j.totalPaise


@needs_mongo
async def test_resettlement_reverses_and_reposts_and_flags_overpayment(db):
    case, ships = await _accepted_case()
    ship = ships[0]
    pay = await _settle(ship)
    from app.routers.finance import confirm_received
    farmer_user = await User.find_one({"isDemo": True, "role": "farmer"})
    pay = await confirm_received(pay, farmer_user, "farmer", None)
    assert pay.status == "paid" and pay.receivedPaise == pay.amountPaise
    # FPO decides a dispute: only half the load was acceptable → re-settlement
    pay2 = await _settle(await Shipment.get(ship.id), kg=int(ship.kg) // 2)
    assert pay2.amountPaise < pay.amountPaise and pay2.status == "disputed"  # buyer overpaid → refund case
    kinds = [j.kind for j in await LedgerJournal.find(LedgerJournal.shipmentId == ship.id).to_list()]
    assert kinds.count("sale_settlement") == 2 and kinds.count("reversal") == 1
    rec = await ledger.reconcile(case.fpoId)
    assert rec["trialBalanceZero"] and not rec["unbalancedJournals"] and not rec["paymentMismatches"]


@needs_mongo
async def test_same_source_key_with_different_amounts_is_refused(db):
    ln = ledger.line
    await ledger.post("transport_paid", "k1", [ln("transporter_payable", "t", debit=10), ln("farmer_payable", "f", credit=10)], "x")
    j, created = await ledger.post("transport_paid", "k1", [ln("transporter_payable", "t", debit=10),
                                                            ln("farmer_payable", "f", credit=10)], "x")
    assert created is False
    with pytest.raises(LedgerError) as e:
        await ledger.post("transport_paid", "k1", [ln("transporter_payable", "t", debit=11), ln("farmer_payable", "f", credit=11)], "x")
    assert e.value.code == "conflict"


@needs_mongo
async def test_payment_flow_claim_confirm_reverse_and_rbac(db, api):
    case, ships = await _accepted_case()
    p1 = await _settle(ships[0])
    p2 = await _settle(ships[1])
    other_fpo = await Fpo(name="Other FPO (test)", district="X", location=case.location).insert()
    async with api.client() as buyer, api.client() as farmer, api.client() as staff, api.client() as admin, \
            api.client() as other_admin, api.client() as anon:
        b1 = await Shipment.get(ships[0].id)
        from app.models import Buyer
        bname = (await Buyer.get(b1.buyerId)).businessName
        await _login(api, buyer, "+919833300001", "buyer", buyer_name=bname)
        await _login(api, farmer, "+919833300002", "farmer", farmer_id=case.farmerId)
        await _login(api, staff, "+919833300003", "fpo_staff", fpo_id=case.fpoId)
        await _login(api, admin, "+919833300004", "fpo_admin", fpo_id=case.fpoId)
        await _login(api, other_admin, "+919833300005", "fpo_admin", fpo_id=other_fpo.id)

        # Unauthorized financial operations
        assert (await anon.post(f"/api/v1/payments/{p1.id}/confirm-received")).status_code == 401
        assert (await buyer.post(f"/api/v1/payments/{p1.id}/confirm-received")).status_code == 403
        assert (await staff.post(f"/api/v1/fpo/payments/{p1.id}/confirm-received", json={"evidence": "seen it"})).status_code == 403
        assert (await other_admin.post(f"/api/v1/fpo/payments/{p1.id}/confirm-received",
                                       json={"evidence": "seen it"})).status_code == 404
        assert (await buyer.get("/api/v1/fpo/ledger/reconciliation")).status_code == 403
        other_rec = (await other_admin.get("/api/v1/fpo/ledger/reconciliation")).json()
        assert other_rec["journals"] == 0  # cannot see our money

        # Buyer claims: not "paid" until the farmer confirms
        r = await buyer.post(f"/api/v1/payments/{p1.id}/paid", json={"method": "upi", "reference": "UPI-777"})
        assert r.status_code == 200 and r.json()["status"] == "claimed"
        assert (await LedgerJournal.find(LedgerJournal.kind == "payment_received").count()) == 0
        # Duplicate payment record: the same UPI reference cannot settle a second payment
        p2_buyer = (await Shipment.get(ships[1].id)).buyerId
        if p2_buyer == b1.buyerId:
            r = await buyer.post(f"/api/v1/payments/{p2.id}/paid", json={"method": "upi", "reference": "UPI-777"})
            assert r.status_code == 409

        # Farmer confirms twice at once → exactly one receipt journal
        rs = await asyncio.gather(*[farmer.post(f"/api/v1/payments/{p1.id}/confirm-received") for _ in range(3)])
        assert all(x.status_code == 200 and x.json()["status"] == "paid" for x in rs)
        assert await LedgerJournal.find(LedgerJournal.kind == "payment_received").count() == 1

        # Staff cannot reverse; other FPO cannot see it; admin reverses once
        rj = await LedgerJournal.find_one(LedgerJournal.kind == "payment_received")
        assert (await staff.post(f"/api/v1/fpo/ledger/journals/{rj.id}/reverse", json={"reason": "wrong one"})).status_code == 403
        assert (await other_admin.post(f"/api/v1/fpo/ledger/journals/{rj.id}/reverse",
                                       json={"reason": "wrong one"})).status_code == 404
        assert (await admin.post(f"/api/v1/fpo/ledger/journals/{rj.id}/reverse", json={"reason": "wrong one"})).status_code == 200
        assert (await admin.post(f"/api/v1/fpo/ledger/journals/{rj.id}/reverse", json={"reason": "again"})).status_code == 409
        sj = await LedgerJournal.get(p1.settlementJournalId)
        assert (await admin.post(f"/api/v1/fpo/ledger/journals/{sj.id}/reverse", json={"reason": "nope"})).status_code == 422
        pay = await Payment.get(p1.id)
        assert pay.status == "claimed" and pay.receivedPaise == 0
        rec = (await admin.get("/api/v1/fpo/ledger/reconciliation")).json()
        assert rec["ok"] is True and rec["trialBalanceZero"] is True

        # Farmer reports money not received on the other payment → disputed, FPO confirms with evidence later
        assert (await farmer.post(f"/api/v1/payments/{p2.id}/not-received", json={"note": "nothing came"})).json()["status"] == "disputed"
        assert (await farmer.post(f"/api/v1/payments/{p2.id}/confirm-received")).status_code == 409
        r = await admin.post(f"/api/v1/fpo/payments/{p2.id}/confirm-received", json={"evidence": "bank statement line 14"})
        assert r.status_code == 200 and r.json()["confirmedByRole"] == "fpo_admin"
