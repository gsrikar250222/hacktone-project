# Pilot readiness: what changed and how to run it

This is the engineering summary of the pilot-safety work (Phases 1–4 on branch `claude/project-thread-ya71ug`).
The full review, with the verified issue register, scores and the GO/NO-GO decision, is in the published
review document linked from the pull request.

## Lifecycle (state machine, `apps/api/app/services/workflow.py`)

```
farmer reports ─▶ FPO triage (weighs, grades; required when CostSettings.requireTriage)
  ─▶ plan (CP-SAT, independently validated; residual kg only) ─▶ farmer accepts
  ─▶ shipment "assigned": buyer must confirm by confirmBy (app, or FPO staff by phone with a note)
       └─ not confirmed in time ─▶ "lapsed": capacity returned, residual re-planned (capped rounds)
  ─▶ FPO books truck (vehicle, driver; refused if the trip costs >5% more than the plan assumed)
  ─▶ FPO weighs each grade at pickup ─▶ "picked_up" (kg frozen; a short pickup re-plans the shortfall)
  ─▶ buyer records receipt (checked against the weighed kg)
       ├─ within tolerance and grade OK ─▶ "delivered", handover awaiting farmer acknowledgement
       │     ├─ farmer/FPO acknowledges, or the dispute window passes ─▶ settled
       │     └─ farmer/FPO disputes within the window ─▶ "disputed"
       └─ short or grade rejected ─▶ "disputed" ─▶ FPO admin decides accepted kg ─▶ settled
  settled = one balanced ledger journal (integer paise) + a Payment due to the farmer
  ─▶ buyer claims paid (unique UPI/bank reference) ─▶ farmer (or FPO staff with evidence) confirms receipt
```

Every transition is a conditional update on the current status inside a MongoDB transaction, together with
any outbox events it causes, so retries and races apply once. Every write endpoint accepts `Idempotency-Key`.

## Money

DARE records obligations; it never holds or moves money. Buyers pay farmers directly. The ledger
(`services/ledger.py`) is double-entry in integer paise: buyer receivable, farmer payable, transporter
payable, platform commission (off by default, and only ever on uplift over the mandi baseline), cash
confirmations, reversals (one per journal), and a reconciliation report (`GET /api/v1/fpo/ledger/reconciliation`).

### Needs professional verification before any real money flows through a partner
- Whether recording farmer payables and buyer receivables makes the FPO or platform a payment aggregator,
  marketplace or commission agent under RBI payment-aggregator rules and the state APMC/market-fee rules.
- GST treatment of the FPO's sale and any platform commission; TDS/TCS on e-commerce operators.
- Escrow or nodal-account structure if a payment partner ever collects from buyers (not built, on purpose).
- Written buyer terms: payment days, weight tolerance, dispute window, rejection rules. The code enforces
  them only as the FPO configures them in `CostSettings`.
- Data protection (DPDP Act 2023): consent text, retention period for farmer phone numbers, photos and voice.

## Background jobs (`python -m app.worker run`)

Every 30 s: expire offers and transport quotes (kept, never deleted), lapse unconfirmed allocations, expire
lots past their spoilage deadline with nothing on a truck, auto-acknowledge deliveries after the dispute
window, and drain the transactional outbox (re-plans, FPO alerts). Outbox events retry with exponential
backoff; after 5 failures they are marked failed, written to the audit log, and FPO admins are alerted.
`python -m app.worker jobs` runs one pass. **The worker must be running in a pilot**; without it,
confirmations never lapse and disputes never auto-close.

## Backup and restore drill

```bash
cd apps/api
uv run python -m scripts.restore_drill --build-source          # throwaway source (CI runs this)
MONGODB_URI=... MONGODB_DB=harvest uv run python -m scripts.restore_drill   # real DB, restores to a copy
```
It dumps, restores into a new database, and fails unless every collection count, index set and the ledger
totals match and the restored ledger reconciles. On Atlas, enable continuous backup (M10 or higher) and run
the same comparison against a point-in-time restore before the pilot starts.

## Known gaps (not done here)
- The FPO web dashboard has no screens yet for triage, buyer phone confirmation, truck booking, pickup
  weighing, dispute decisions or transport quotes. The API supports them; staff need these screens (or a
  trained operator using the API docs) before an assisted pilot.
- The public static website runs a simplified in-browser greedy engine, so its worked example shows ₹7,656 for the demo lot (CP-SAT on the live API finds ₹7,836). The figures are now labelled "example (demo data)".
- Nothing here is deployed. No real buyers, farmers or transporters have used it.
