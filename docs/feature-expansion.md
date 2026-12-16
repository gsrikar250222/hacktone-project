# Advanced feature expansion: implementation report

Eight features were added on top of the existing FastAPI + MongoDB API, the React FPO website and the Expo
farmer/buyer app. They reuse the existing auth, roles, models, DARE engine, ledger and design system. Nothing
calls an external API or an AI provider. Every number comes from records in the database or from deterministic
code in this repository.

Ground rules kept everywhere:

- **No invented data.** No feature makes up prices, buyers, quantities or transactions. Simulations re-use the
  lot's real offers and today's real mandi price; when data is missing, the screen says so.
- **Actual and estimate are kept apart.** "Actual" means posted ledger journals and recorded payments.
  "Estimate" is always labelled, and the farmer's profit uses actuals only.
- **Scores never act on their own.** Performance scores and anomaly flags are for guidance and human review.
  They are never used to choose buyers, set prices, suspend accounts or hold money.
- **DARE and the ledger are unchanged.** The what-if simulator and cart checkout call the same planner and the
  same independent validator. No new code writes to the ledger.

## Summary

| # | Feature | Where | Algorithm |
|---|---------|-------|-----------|
| 1 | DARE what-if simulator | API, FPO case page, farmer case screen | Re-run the real planner (CP-SAT, 3 s) on changed copies of the lot's planning inputs |
| 2 | Farm expense & profit calculator | API, farmer app "Farm" tab | Profit = ledger-settled net − own expenses; break-even ₹/kg |
| 3 | Smart harvest calendar | API, farmer app, FPO "Harvests" page | Daily supply pressure score, least-squares mandi trend direction |
| 4 | Multi-lot buyer cart | API, buyer app | Rescue-first allocation of one capacity (optimal greedy for a single constraint) |
| 5 | FPO financial dashboard | API, FPO "Finance" page, CSV export | Ledger aggregation, receivables aging, reconciliation |
| 6 | Offline farmer mode | Farmer app, API bundle | Persistent sync queue with backoff + idempotency; one ETag-cached bundle |
| 7 | Farmer performance analytics | API, farmer app, FPO "Performance" page | Weighted transparent score, renormalised over parts with data |
| 8 | Fraud & anomaly detection | API, FPO "Alerts" page | Modified z-score (median/MAD) + explicit rules; review only |

## What existed vs what was missing

| # | Already there | Missing (added here) |
|---|---------------|----------------------|
| 1 | DARE planner, plan snapshots, validator, re-plan on events | A way to ask "what if I wait / sort better / a buyer drops out" without saving a plan |
| 2 | Ledger with per-shipment settlements, payments, receipts | Farmer's own costs; profit and break-even; clear actual vs estimate |
| 3 | Mandi price series, rescue cases with spoilage deadlines | Planned harvests; any view of when the FPO's supply will pile up |
| 4 | One offer per lot from the buyer's lot screen; general daily-capacity offers | Spreading one truck's capacity over several lots in one go |
| 5 | `reports.csv`, per-case money, ledger reconciliation | FPO-level P&L, receivables aging, by crop / buyer / month, ledger export |
| 6 | Offline SOS queue, cached GETs, offline banner | Offline writes for new records, retry with backoff, a visible sync status, cheap refresh |
| 7 | Raw case and shipment records | Per-farmer metrics and an explainable score |
| 8 | Disputes, audit log, ledger reconcile | Automatic checks that surface suspicious patterns to a human |

## 1. DARE what-if simulator

`app/services/plans.py` was split, without changing behaviour, into `planning_inputs()` (gates, baseline,
offers, costs, trucks, distances), `run_engine()` and `solve_inputs()`. `compute_plan()` still calls the three in
order, so every existing plan test still passes.

`app/services/simulator.py` takes up to 6 scenarios. Each one deep-copies the inputs and changes only what the
user asked:

- `waitHours` (0–72): offers and buyer windows that end before then drop out; the spoilage deadline gets closer.
  Prices are **not** forecast.
- `gradeSplit` (sums to 100), `qtyKg` (capped at what is left), `excludeBuyerIds`, `minPricePerKg`,
  `requireQuotedTransport`.

The scenario runs through the same engine and validator. If CP-SAT validation fails, the result hides the plan
lines and net instead of showing an unchecked number. The response lists each scenario's change, net, the
difference from today, a verdict and plain reasons ("Buyer X's offer ends before then").

`POST /api/v1/cases/{id}/what-if`: farmer (own lot), FPO admin and staff (own FPO), super admin. Returns 409 on
closed lots. Limited to 20 a minute. Nothing is saved and no buyer is notified.

UI: an FPO case page panel (wait hours, price floor, grade split) and a farmer card with "Sell 12 h later",
"Sell 24 h later" and "If sorted better". Both show the disclaimer.

## 2. Farm expense & profit calculator

Model `FarmExpense` (`farm_expenses`): crop, category (11 values), amount in paise, date (not in the future),
optional lot (must be the farmer's own, same crop), note, `clientId` (unique per farmer, so offline retries
never double-count), soft delete.

`GET /api/v1/farm/profit` returns:

- `actual`: sales gross, transport, commission and settled net from `sale_settlement` journals (minus
  reversals), received from `payment_received`, still owed, kg sold, expenses, **profit = settled net −
  expenses**, net ₹/kg, break-even ₹/kg (expenses ÷ kg sold), margin.
- `estimate`: open, unsettled loads at their plan price, labelled "Not money received". It is never added to
  profit.
- By category, and per lot.

Endpoints: `POST/GET /api/v1/farm/expenses` (filters crop, lot, from, to), `PATCH/DELETE
/api/v1/farm/expenses/{id}`. Farmers only, and only their own records.

## 3. Smart harvest calendar

Model `HarvestPlan` (`harvest_plans`): crop, variety, area, expected kg (the farmer's own estimate),
window of 31 days or less, status planned/harvested/cancelled, `clientId`.

`app/services/harvest.py`, for each day in the window:

- `othersPlannedKg`: other FPO members' planned kg for the crop, spread evenly over their windows.
- `stuckLotsKg`: open rescue lots of the crop whose deadline falls on that day.
- `knownDemandKg`: open buyer offers' remaining capacity valid that day (zero and flagged when unknown).
- `pressureKg = othersPlannedKg + stuckLotsKg − knownDemandKg`. The suggested day has the lowest pressure,
  with ties going to the earliest day. Reasons are listed.

Also returned: a "sell by" time in shade and in sun, from the existing shelf-life table, and the mandi trend
direction from a least-squares slope over the last 14 days of real prices ("Not enough prices" under 4
points). It shows a direction only, never a predicted price.

Endpoints: `POST/GET /api/v1/farm/harvests`, `PATCH /api/v1/farm/harvests/{id}` (farmer), and `GET
/api/v1/fpo/harvest-calendar?from&to&crop` (FPO roles, 92 days or less): kg per crop per day, busiest day,
open demand.

## 4. Multi-lot buyer cart

Model `BuyerCart` (`buyer_carts`): items (lot, prices per grade, max kg), total capacity, status open or
checked out, result. Each buyer has at most one open cart (unique partial index). `BuyerOffer` gained optional
`targetCaseId` and `cartId`. A targeted offer is only ever used for its own lot: `gather_candidates` and the
buyer re-plan both filter on it.

Allocation (`app/services/cart.py`) is a single-constraint LP. Lots are ranked rescue-first (fewest hours
left, then nearest, then case number) and filled up to their max until capacity runs out. For one capacity
constraint and a linear objective, this is optimal (fractional knapsack). The cart shows the most the buyer
would pay at their own prices and the lot's grade split, labelled as an estimate.

Checkout (`POST /api/v1/buyer/cart/checkout`) runs one Mongo transaction. It re-checks every lot (still open,
same FPO network, buyer active), creates one lot-targeted offer per allocated lot and closes the cart, so a
double tap returns 409. After that, DARE re-plans each lot and saves the new plan **only if it pays the farmer
more** than the current one. Nothing is bought until the normal plan → accept → confirm flow runs.

Endpoints: `GET /api/v1/buyer/cart`, `PUT/DELETE /api/v1/buyer/cart/items/{caseId}`, `PUT
/api/v1/buyer/cart/capacity`, `POST /api/v1/buyer/cart/checkout`, `GET /api/v1/buyer/cart/history`. Buyers
only. Every change is audited.

## 5. FPO financial dashboard

`app/services/fpo_finance.py` and `money_view.py` read only the ledger, shipments and payments:

- Actual: gross sales, transport, FPO commission, farmers' net, received, outstanding.
- Receivables aging by days since settlement (not due, 1–7, 8–30, over 30) plus the 10 most overdue loads.
- Estimate (separate): accepted but unsettled loads.
- By crop, by buyer (with average days to pay), by month, and a reconciliation check (debits = credits,
  per-account balances).

Endpoints: `GET /api/v1/fpo/finance/summary?from&to` (FPO admin, staff and super admin) and `GET
/api/v1/fpo/finance/export.csv` (admin only, audited, cells protected against spreadsheet formula injection).

## 6. Offline farmer mode

- `apps/mobile/src/lib/syncQueue.ts` is a pure, unit-tested queue on AsyncStorage. Each record gets a
  `clientId` and an Idempotency-Key. Network errors, 5xx, 408, 429 and 401 retry with backoff (5 s, doubling,
  capped at 30 min). Any other 4xx marks the item "Not accepted" with the server's reason, so the farmer can
  retry or discard. Nothing is dropped silently.
- The queue flushes when the network returns (NetInfo, next to the existing SOS queue) and on screen focus.
- `GET /api/v1/farm/offline-bundle` returns lots, 7-day prices for the farmer's crops, expenses, harvests with
  advice, profit, performance and unread count in one response, with a SHA-256 ETag and `304` on
  `If-None-Match`. A 2G refresh with no changes costs a few bytes.
- The "Sync status" screen shows the last sync time, waiting and refused items, Retry, Discard and Sync now.

## 7. Farmer performance analytics

`app/services/performance.py` computes from records only: lots reported, rescued, decided; settled and received
money; extra earned over the mandi; listing accuracy (weighed vs listed kg gap, FPO correction requests); hours
to accept a plan; active months in the last 6; payment follow-up.

The score is a weighted average with published weights: rescue rate 30, listing accuracy 25, responsiveness
20, participation 15, payment follow-up 10. Parts with no data are left out and the rest renormalised. Every
part's points and weight are returned and shown. Disclaimer: "Guidance only… Never used to choose buyers, set
prices or penalise anyone." The planner does not read it.

Endpoints: `GET /api/v1/farm/performance` (the farmer's own), `GET /api/v1/fpo/farmers/performance?sort=` and
`GET /api/v1/fpo/farmers/{id}/performance` (FPO roles, own FPO only).

## 8. Fraud & anomaly detection

`app/services/anomaly.py` runs 8 checks over the FPO's own records:

1. `offer_price_outlier`: modified z-score `0.6745·(x − median)/MAD` against all open offers of the crop,
   flagged when |z| > 3.5 and there are at least 5 peers.
2. `quantity_overstated`: a farmer's weighed kg repeatedly well below the listed kg.
3. `buyer_short_receipts`: a buyer repeatedly records less received than dispatched.
4. `payment_claim_disputed`: a buyer marked "paid" and the farmer said the money did not arrive.
5. `buyer_cancels_after_confirm`: repeated cancellations after confirming loads.
6. `listing_burst`: many lots from one farmer in a short time.
7. `duplicate_listing`: open lots with the same crop and quantity close together.
8. `ledger_mismatch`: the ledger does not reconcile.

Each flag has a score, severity, plain-language explanation and the evidence (the records it came from). Flags
are upserted by a stable key, so a re-scan keeps a human's review decision. Flags that are no longer seen are
marked inactive, not deleted.

Endpoints: `POST /api/v1/fpo/anomalies/scan` (FPO roles, 6 a minute), `GET /api/v1/fpo/anomalies?status=`
and `POST /api/v1/fpo/anomalies/{id}/review` (admin only; decision confirmed / reviewed_ok / dismissed, note of
5 or more characters, audited). Reviewing changes **only the flag**. There is no code path from a flag to an
account, offer, price or payment, and a test checks this.

## Database and migrations

New collections: `farm_expenses`, `harvest_plans`, `buyer_carts`, `anomaly_flags`. New optional fields:
`buyer_offers.targetCaseId`, `buyer_offers.cartId`. All are in `ALL_DOCUMENTS`, so the existing migration step
`uv run python -m scripts.setup_db` creates the collections, `$jsonSchema` validators and indexes (unique
`clientId` per farmer, one open cart per buyer, unique flag key per FPO). It is idempotent and safe to re-run on
a live database. Existing documents need no backfill because the new fields are optional.

## Role-based access

| Endpoint group | Farmer | Buyer | FPO staff | FPO admin | Super admin |
|---|---|---|---|---|---|
| What-if | own lots | – | own FPO | own FPO | all |
| Farm expenses, profit, harvests, performance, bundle | own | – | – | – | – |
| Buyer cart | – | own | – | – | – |
| FPO finance summary | – | – | own FPO | own FPO | all |
| Finance CSV export | – | – | – | own FPO | all |
| Harvest calendar, farmer performance | – | – | own FPO | own FPO | all |
| Anomaly scan and list | – | – | own FPO | own FPO | all |
| Anomaly review | – | – | – | own FPO | all |

## UI

- FPO website (`apps/web/src/pages/FpoInsights.jsx`): Finance, Harvests, Performance and Alerts tabs, and the
  What-if panel on the case page. Each has loading skeletons, empty states, retry on error and success
  messages, and works at phone width.
- Farmer app: a new Farm tab (money, costs), Harvest calendar, My performance, Sync status, and What-if on the
  lot screen. English and Telugu.
- Buyer app: "Add to cart" on a lot, a Cart button on Surplus, and a Cart screen (capacity, allocation,
  checkout).

## Known limits

- Mandi trend is a direction from recent prices, not a forecast. With fewer than 4 prices it says so.
- Harvest demand counts only offers already posted. Future demand is unknown and is shown as unknown.
- The performance score needs some history; new farmers see "Not enough records yet".
- Anomaly checks need peers: the price check stays quiet with fewer than 5 comparable offers.
