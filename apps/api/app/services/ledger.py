"""Double-entry ledger in integer paise (record-keeping only: DARE never holds or moves funds).

Accounts (balance = debits − credits):

    buyer_receivable     party buyer:<id>        what a buyer still owes for produce it accepted   (debit)
    farmer_payable       party farmer:<id>       what a farmer is still owed                       (credit)
    transporter_payable  party transporter:<id>  what a transporter is still owed for a trip       (credit)
    platform_commission  party platform          commission DARE has earned (0 until legal advice) (credit)

Journals (each one document, balanced, append-only, unique sourceKey):

    sale_settlement   Dr buyer_receivable gross
                      Cr farmer_payable   gross − transport − commission
                      Cr transporter_payable transport          (farmer bears transport: net-after-transport)
                      Cr platform_commission commission
    payment_received  Dr farmer_payable  x / Cr buyer_receivable x        (farmer confirmed the money arrived)
    transport_paid    Dr transporter_payable x / Cr buyer_receivable x    (buyer paid the truck on the farmer's
                      behalf) or Cr farmer_payable x                       (farmer paid the truck himself)
    reversal          every line of the original with debit and credit swapped; at most one per journal

Every rupee shown to a farmer as "paid" must trace to a payment_received journal confirmed by the
farmer or by FPO staff with evidence, never to the buyer's own claim.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from beanie import PydanticObjectId
from pymongo.errors import DuplicateKeyError

from ..models import LedgerJournal, LedgerLine, utcnow

ACCOUNTS = ("buyer_receivable", "farmer_payable", "transporter_payable", "platform_commission")


class LedgerError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.status = code, status


def to_paise(rupees: float | int | str | Decimal) -> int:
    """Exact rupees → paise, half-up (never binary float rounding)."""
    return int((Decimal(str(rupees)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupees(paise: int) -> float:
    return paise / 100


def line(account: str, party: str, debit: int = 0, credit: int = 0, memo: str | None = None) -> LedgerLine:
    return LedgerLine(account=account, party=party, debitPaise=debit, creditPaise=credit, memo=memo)


def check_balanced(lines: list[LedgerLine]) -> int:
    """Raise unless every line is one-sided, integer, positive, on a known account, and Σdr = Σcr > 0."""
    if len(lines) < 2:
        raise LedgerError("unbalanced", "A journal needs at least two lines", 422)
    dr = cr = 0
    for ln in lines:
        if ln.account not in ACCOUNTS:
            raise LedgerError("bad_account", f"Unknown account {ln.account}", 422)
        if not isinstance(ln.debitPaise, int) or not isinstance(ln.creditPaise, int):
            raise LedgerError("not_integer", "Amounts must be integer paise", 422)
        if (ln.debitPaise > 0) == (ln.creditPaise > 0):
            raise LedgerError("bad_line", "Each line is either a debit or a credit, and not zero", 422)
        dr += ln.debitPaise
        cr += ln.creditPaise
    if dr != cr:
        raise LedgerError("unbalanced", f"Debits {dr} ≠ credits {cr}", 422)
    return dr


async def post(kind: str, source_key: str, lines: list[LedgerLine], narrative: str, *, fpo_id=None, case_id=None,
               shipment_id=None, payment_id=None, reversal_of=None, actor=None, actor_role: str | None = None,
               is_demo: bool = False, session=None) -> tuple[LedgerJournal, bool]:
    """Insert one balanced journal. Idempotent on source_key: posting the same event again returns the existing
    journal (created=False) if its lines are identical, and refuses if they differ."""
    lines = [ln for ln in lines if ln.debitPaise or ln.creditPaise]
    total = check_balanced(lines)
    j = LedgerJournal(sourceKey=source_key, kind=kind, fpoId=fpo_id, caseId=case_id, shipmentId=shipment_id,
                      paymentId=payment_id, reversalOf=reversal_of, lines=lines, totalPaise=total, narrative=narrative,
                      postedBy=actor, postedByRole=actor_role, postedAt=utcnow(), isDemo=is_demo)
    # Look first: inside a transaction a failed insert aborts the whole transaction, so a duplicate must be
    # detected by a read. The unique indexes still guarantee exactly-once under races (the loser's
    # transaction gets a write conflict and is retried, and then this read finds the winner's journal).
    existing = await LedgerJournal.find_one(LedgerJournal.sourceKey == source_key, session=session)
    if existing is None and reversal_of is not None and await LedgerJournal.find_one(
            LedgerJournal.reversalOf == reversal_of, session=session):
        raise LedgerError("already_reversed", "This journal was already reversed")
    if existing is None:
        try:
            await j.insert(session=session)
            return j, True
        except DuplicateKeyError:
            if session is not None:
                raise  # let the transaction abort and retry; the retry takes the read path above
            existing = await LedgerJournal.find_one(LedgerJournal.sourceKey == source_key)
            if existing is None:
                raise LedgerError("already_reversed", "This journal was already reversed") from None
    if [x.model_dump() for x in existing.lines] != [x.model_dump() for x in lines]:
        raise LedgerError("conflict", f"{source_key} was already posted with different amounts")
    return existing, False


def settlement_lines(*, buyer_id, farmer_id, transporter: str, gross: int, transport: int,
                     commission: int) -> list[LedgerLine]:
    """If the truck cost more than the accepted produce is worth (a load mostly rejected), the farmer's line
    becomes a debit: the farmer owes the shortfall. Nothing is hidden by clamping to zero."""
    if min(gross, transport, commission) < 0:
        raise LedgerError("bad_amounts", "Amounts cannot be negative", 422)
    net = gross - transport - commission
    farmer = (line("farmer_payable", f"farmer:{farmer_id}", credit=net, memo="farmer net") if net >= 0 else
              line("farmer_payable", f"farmer:{farmer_id}", debit=-net, memo="truck cost above accepted value"))
    return [
        line("buyer_receivable", f"buyer:{buyer_id}", debit=gross, memo="produce accepted by buyer"),
        farmer,
        line("transporter_payable", f"transporter:{transporter}", credit=transport, memo="truck hire"),
        line("platform_commission", "platform", credit=commission, memo="commission on uplift"),
    ]


def commission_paise(gross: int, transport: int, handling: int, mandi_value: int, bp: int) -> int:
    """Commission is charged on uplift over the mandi only, never on gross; 0 when there is no uplift."""
    uplift = gross - transport - handling - mandi_value
    return max(uplift, 0) * bp // 10_000


async def reverse(journal_id: PydanticObjectId, reason: str, *, actor=None, actor_role=None,
                  session=None) -> LedgerJournal:
    orig = await LedgerJournal.get(journal_id, session=session)
    if orig is None:
        raise LedgerError("not_found", "Journal not found", 404)
    if orig.kind == "reversal":
        raise LedgerError("reverse_reversal", "Post a new journal instead of reversing a reversal", 422)
    swapped = [line(ln.account, ln.party, debit=ln.creditPaise, credit=ln.debitPaise, memo=f"reversal: {ln.memo or ''}"[:200])
               for ln in orig.lines]
    j, created = await post("reversal", f"reversal:{orig.id}", swapped, f"Reversal of {orig.sourceKey}: {reason}"[:300],
                            fpo_id=orig.fpoId, case_id=orig.caseId, shipment_id=orig.shipmentId,
                            payment_id=orig.paymentId, reversal_of=orig.id, actor=actor, actor_role=actor_role,
                            is_demo=orig.isDemo, session=session)
    if not created:
        raise LedgerError("already_reversed", "This journal was already reversed")
    return j


async def balances(match: dict[str, Any] | None = None) -> dict[tuple[str, str], int]:
    """(account, party) → balance in paise (debits − credits)."""
    out: dict[tuple[str, str], int] = defaultdict(int)
    async for j in LedgerJournal.find(match or {}):
        for ln in j.lines:
            out[(ln.account, ln.party)] += ln.debitPaise - ln.creditPaise
    return dict(out)


async def shipment_outstanding(shipment_id) -> int:
    """What the buyer still owes on one shipment (buyer_receivable balance across its journals)."""
    total = 0
    async for j in LedgerJournal.find(LedgerJournal.shipmentId == shipment_id):
        for ln in j.lines:
            if ln.account == "buyer_receivable":
                total += ln.debitPaise - ln.creditPaise
    return total


async def reconcile(fpo_id: PydanticObjectId | None) -> dict:
    """Independent checks a finance reviewer would run: every journal balanced, the trial balance is zero,
    every payment's status agrees with the ledger, and which payments are overdue."""
    from ..models import Payment
    match = {"fpoId": fpo_id} if fpo_id else {}
    unbalanced, dr, cr, n = [], 0, 0, 0
    async for j in LedgerJournal.find(match):
        n += 1
        jd = sum(ln.debitPaise for ln in j.lines)
        jc = sum(ln.creditPaise for ln in j.lines)
        dr, cr = dr + jd, cr + jc
        if jd != jc or jd != j.totalPaise:
            unbalanced.append(str(j.id))
    mismatches, overdue = [], []
    now = utcnow()
    async for p in Payment.find(match):
        out = await shipment_outstanding(p.shipmentId)
        settled = p.settlementJournalId is not None
        expected = (p.amountPaise - p.receivedPaise) if settled else 0
        if out != expected or (p.status == "paid") != (settled and p.receivedPaise == p.amountPaise > 0):
            mismatches.append({"paymentId": str(p.id), "status": p.status, "ledgerOutstandingPaise": out,
                               "expectedPaise": expected})
        if p.status in ("pending", "claimed") and p.dueAt and p.dueAt < now:
            overdue.append({"paymentId": str(p.id), "amountPaise": p.amountPaise, "dueAt": p.dueAt.isoformat(),
                            "status": p.status})
    bal = await balances(match)
    by_account: dict[str, int] = defaultdict(int)
    for (acct, _), v in bal.items():
        by_account[acct] += v
    return {"journals": n, "debitsPaise": dr, "creditsPaise": cr, "trialBalanceZero": dr == cr,
            "unbalancedJournals": unbalanced, "paymentMismatches": mismatches, "overduePayments": overdue,
            "byAccountPaise": dict(by_account), "ok": dr == cr and not unbalanced and not mismatches}
