"""Money records: farmer confirms receipt, FPO confirms on the farmer's behalf, reversals, reconciliation.

DARE records obligations and confirmations; it never collects, holds or pays out funds.
"""
from __future__ import annotations

from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..deps import client_ip, current_farmer, require_roles
from ..models import LedgerJournal, Payment, RescueCase, Shipment, User, utcnow
from ..services import ledger
from ..services.audit import audit
from ..services.ledger import LedgerError
from ..services.tx import TxAbort, run_in_transaction

router = APIRouter(prefix="/api/v1", tags=["finance"])
fpo_admin = require_roles("fpo_admin", "super_admin")
fpo_user = require_roles("fpo_admin", "fpo_staff", "super_admin")


class PaymentStatusOut(BaseModel):
    id: str
    shipmentId: str
    amountPaise: int
    receivedPaise: int
    status: str
    method: str | None
    reference: str | None
    dueAt: str | None
    paidAt: str | None
    confirmedByRole: str | None


def _out(p: Payment) -> PaymentStatusOut:
    return PaymentStatusOut(id=str(p.id), shipmentId=str(p.shipmentId), amountPaise=p.amountPaise,
                            receivedPaise=p.receivedPaise, status=p.status, method=p.method, reference=p.reference,
                            dueAt=p.dueAt.isoformat() if p.dueAt else None,
                            paidAt=p.paidAt.isoformat() if p.paidAt else None, confirmedByRole=p.confirmedByRole)


def _http(e: LedgerError) -> HTTPException:
    return HTTPException(e.status, str(e))


async def confirm_received(p: Payment, user: User | None, role: str, evidence: str | None,
                           extra: dict | None = None) -> Payment:
    """One transaction: payment → paid (conditional) + payment_received journal for what is still owed.
    `user` is None when the payment gateway confirmed the money (role "gateway")."""
    actor = user.id if user else None

    async def tx(session):
        cur = await Payment.get(p.id, session=session)
        if cur.status == "paid":
            return cur  # idempotent
        if cur.status not in ("pending", "claimed"):
            raise TxAbort(HTTPException(409, f"Payment is {cur.status}; the FPO must resolve it first"))
        if cur.settlementJournalId is None:
            raise TxAbort(HTTPException(409, "Nothing is owed yet: the delivery is not settled"))
        due = cur.amountPaise - cur.receivedPaise
        if due <= 0:
            raise TxAbort(HTTPException(409, "Nothing outstanding on this payment"))
        lines = [ledger.line("farmer_payable", f"farmer:{cur.farmerId}", debit=due, memo="money received"),
                 ledger.line("buyer_receivable", f"buyer:{cur.buyerId}", credit=due, memo="paid to farmer")]
        try:
            j, _ = await ledger.post("payment_received", f"receipt:{cur.id}:{cur.receivedPaise}", lines,
                                     f"Farmer received ₹{due / 100:,.2f} (confirmed by {role})", fpo_id=cur.fpoId,
                                     case_id=cur.caseId, shipment_id=cur.shipmentId, payment_id=cur.id, actor=actor,
                                     actor_role=role, is_demo=cur.isDemo, session=session)
        except LedgerError as e:
            raise TxAbort(_http(e)) from None
        now = utcnow()
        res = await Payment.get_pymongo_collection().update_one(
            {"_id": cur.id, "status": cur.status, "receivedPaise": cur.receivedPaise},
            {"$set": {"status": "paid", "receivedPaise": cur.amountPaise, "paidAt": now, "confirmedBy": actor,
                      "confirmedByRole": role, "confirmEvidence": evidence, "receiptJournalId": j.id,
                      "updatedAt": now, **(extra or {})}}, session=session)
        if res.modified_count == 0:
            raise TxAbort(HTTPException(409, "Payment changed; retry"))
        return await Payment.get(cur.id, session=session)

    return await run_in_transaction(tx)


# ── Farmer ────────────────────────────────────────────────────────────────
@router.post("/payments/{payment_id}/confirm-received", response_model=PaymentStatusOut)
async def farmer_confirm(payment_id: PydanticObjectId, request: Request, fu=Depends(current_farmer)):
    user, farmer = fu
    p = await Payment.find_one(Payment.id == payment_id, Payment.farmerId == farmer.id)
    if p is None:
        raise HTTPException(404, "Payment not found")
    p = await confirm_received(p, user, "farmer", None)
    await audit(user.id, "payment.confirmed_received", "payments", p.id, after={"receivedPaise": p.receivedPaise},
                ip=client_ip(request))
    return _out(p)


class NotReceivedIn(BaseModel):
    note: str = Field(min_length=3, max_length=300)


@router.post("/payments/{payment_id}/not-received", response_model=PaymentStatusOut)
async def farmer_not_received(payment_id: PydanticObjectId, body: NotReceivedIn, request: Request,
                              fu=Depends(current_farmer)):
    """The buyer claims it paid but nothing arrived: the payment is disputed and goes to the FPO."""
    user, farmer = fu
    res = await Payment.get_pymongo_collection().update_one(
        {"_id": payment_id, "farmerId": farmer.id, "status": {"$in": ["pending", "claimed"]}},
        {"$set": {"status": "disputed", "updatedAt": utcnow()}})
    p = await Payment.find_one(Payment.id == payment_id, Payment.farmerId == farmer.id)
    if p is None:
        raise HTTPException(404, "Payment not found")
    if res.modified_count == 0 and p.status != "disputed":
        raise HTTPException(409, f"Payment is {p.status}")
    await audit(user.id, "payment.not_received", "payments", p.id, after={"note": body.note}, ip=client_ip(request))
    return _out(p)


# ── FPO (staff-assisted) ──────────────────────────────────────────────────
def _fpo_filter(user: User) -> dict:
    if user.role == "super_admin":
        return {}
    if not user.fpoId:
        raise HTTPException(403, "No FPO assigned to this account")
    return {"fpoId": user.fpoId}


class EvidenceIn(BaseModel):
    evidence: str = Field(min_length=5, max_length=500, description="e.g. bank statement line, UPI ref seen on farmer's phone")


@router.post("/fpo/payments/{payment_id}/confirm-received", response_model=PaymentStatusOut, tags=["fpo"])
async def fpo_confirm(payment_id: PydanticObjectId, body: EvidenceIn, request: Request, user: User = Depends(fpo_admin)):
    """FPO admin confirms receipt on a farmer's behalf (farmer without a phone). Evidence is required."""
    p = await Payment.find_one({"_id": payment_id, **_fpo_filter(user)})
    if p is None:
        raise HTTPException(404, "Payment not found")
    if p.status == "disputed":
        # Resolving a payment dispute: the FPO saw the money arrive.
        await Payment.get_pymongo_collection().update_one({"_id": p.id, "status": "disputed"},
                                                          {"$set": {"status": "claimed"}})
        p = await Payment.get(p.id)
    p = await confirm_received(p, user, "super_admin" if user.role == "super_admin" else "fpo_admin", body.evidence)
    await audit(user.id, "payment.confirmed_by_fpo", "payments", p.id, after={"evidence": body.evidence},
                ip=client_ip(request))
    return _out(p)


class TransportPaidIn(BaseModel):
    payer: Literal["buyer", "farmer"]
    amountPaise: int = Field(gt=0)
    reference: str = Field(min_length=3, max_length=80)


@router.post("/fpo/shipments/{shipment_id}/transport-paid", tags=["fpo"])
async def transport_paid(shipment_id: PydanticObjectId, body: TransportPaidIn, request: Request,
                         user: User = Depends(fpo_admin)):
    s = await Shipment.get(shipment_id)
    case = await RescueCase.get(s.caseId) if s else None
    if s is None or (user.role != "super_admin" and case.fpoId != user.fpoId):
        raise HTTPException(404, "Shipment not found")
    owed = 0
    async for j in LedgerJournal.find(LedgerJournal.shipmentId == s.id):
        for ln in j.lines:
            if ln.account == "transporter_payable":
                owed += ln.creditPaise - ln.debitPaise
    if body.amountPaise > owed:
        raise HTTPException(409, f"Only {owed} paise is owed to the transporter on this shipment")
    party = f"transporter:{s.transporterId or 'unassigned'}"
    credit = (ledger.line("buyer_receivable", f"buyer:{s.buyerId}", credit=body.amountPaise, memo="buyer paid the truck")
              if body.payer == "buyer" else
              ledger.line("farmer_payable", f"farmer:{case.farmerId}", credit=body.amountPaise, memo="farmer paid the truck"))
    try:
        j, created = await ledger.post("transport_paid", f"transport:{s.id}:{body.reference}",
                                       [ledger.line("transporter_payable", party, debit=body.amountPaise), credit],
                                       f"{case.caseNo}: truck paid by {body.payer} (ref {body.reference})",
                                       fpo_id=case.fpoId, case_id=case.id, shipment_id=s.id, actor=user.id,
                                       actor_role=user.role, is_demo=s.isDemo)
    except LedgerError as e:
        raise _http(e) from None
    if created:
        await audit(user.id, "ledger.transport_paid", "ledger_journals", j.id, after=body.model_dump(), ip=client_ip(request))
    return {"journalId": str(j.id), "created": created}


class ReverseIn(BaseModel):
    reason: str = Field(min_length=5, max_length=200)


@router.post("/fpo/ledger/journals/{journal_id}/reverse", tags=["fpo"])
async def reverse_journal(journal_id: PydanticObjectId, body: ReverseIn, request: Request,
                          user: User = Depends(fpo_admin)):
    """Correct a mistake by posting the exact opposite journal (never by editing). One reversal per journal.
    Reversing a receipt puts the payment back to outstanding."""
    j = await LedgerJournal.find_one({"_id": journal_id, **_fpo_filter(user)})
    if j is None:
        raise HTTPException(404, "Journal not found")
    if j.kind == "sale_settlement":
        raise HTTPException(422, "Settlements change only through a delivery dispute decision (re-settlement)")

    async def tx(session):
        try:
            rev = await ledger.reverse(j.id, body.reason, actor=user.id, actor_role=user.role, session=session)
        except LedgerError as e:
            raise TxAbort(_http(e)) from None
        if j.kind == "payment_received" and j.paymentId:
            amt = sum(ln.debitPaise for ln in j.lines if ln.account == "farmer_payable")
            p = await Payment.get(j.paymentId, session=session)
            await Payment.get_pymongo_collection().update_one(
                {"_id": p.id}, {"$set": {"status": "claimed" if p.reference else "pending",
                                         "receivedPaise": max(p.receivedPaise - amt, 0), "paidAt": None,
                                         "receiptJournalId": None, "updatedAt": utcnow()}}, session=session)
        return rev

    rev = await run_in_transaction(tx)
    await audit(user.id, "ledger.reversed", "ledger_journals", j.id, after={"reversal": str(rev.id), "reason": body.reason},
                ip=client_ip(request))
    return {"reversalId": str(rev.id)}


@router.get("/fpo/ledger/journals", tags=["fpo"])
async def journals(user: User = Depends(fpo_user), caseId: PydanticObjectId | None = None,
                   limit: int = Query(100, ge=1, le=500)):
    flt = _fpo_filter(user)
    if caseId:
        flt["caseId"] = caseId
    rows = await LedgerJournal.find(flt).sort("-postedAt").limit(limit).to_list()
    return [{"id": str(j.id), "kind": j.kind, "sourceKey": j.sourceKey, "totalPaise": j.totalPaise,
             "narrative": j.narrative, "postedAt": j.postedAt.isoformat(), "reversalOf": str(j.reversalOf) if j.reversalOf else None,
             "lines": [ln.model_dump() for ln in j.lines]} for j in rows]


@router.get("/fpo/ledger/reconciliation", tags=["fpo"])
async def reconciliation(user: User = Depends(fpo_user), fpoId: PydanticObjectId | None = None):
    fpo_id = user.fpoId if user.role != "super_admin" else fpoId
    if user.role != "super_admin" and not fpo_id:
        raise HTTPException(403, "No FPO assigned to this account")
    return await ledger.reconcile(fpo_id)
