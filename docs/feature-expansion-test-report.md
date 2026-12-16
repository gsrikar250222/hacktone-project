# Feature expansion: security and regression test report

Run on 2026-12-16 against MongoDB 8 (single-node replica set), on branch `claude/project-thread-q3u1ii`.

## Results

| Suite | Command | Result |
|---|---|---|
| API lint | `cd apps/api && uv run ruff check .` | All checks passed |
| API tests (all) | `cd apps/api && uv run pytest -q` | **465 passed** (baseline before this work: 438) |
| Shared types | `npm run check -w @harvest/shared` | Generated types match `openapi.json` |
| Web lint | `npm run lint` | 0 errors (existing warnings only) |
| Web unit tests | `npm test -w @harvest/web` | 12 passed (3 files) |
| Web build | `npm run build -w @harvest/web` | Built |
| Mobile types | `cd apps/mobile && npx tsc --noEmit` | Clean |
| Mobile unit tests | `cd apps/mobile && npm test` | 5 passed (offline sync queue) |
| End to end | `cd e2e && ./run.sh` | 6 of 6 scripts passed |

End-to-end output:

```
ok: re-plan reached the farmer in 114 ms, new plan ₹7,440
ok: FPO web screens
ok: transporter portal
ok: super admin console
ok: FPO what-if, finance, harvest calendar, performance and alerts (desktop + phone width)
ok: farmer costs (online + offline sync), harvest plan, performance; buyer cart checkout
```

The first four are the existing end-to-end checks, unchanged and still passing. All 438 existing API tests still
pass, including DARE engine parity, ledger double-entry and reconciliation, and plan versioning.

## New tests per feature

| Feature | File | Tests | What they prove |
|---|---|---|---|
| 1 What-if | `tests/test_feature1_what_if.py` | 5 | Uses only the lot's real offers; waiting drops expiring offers; no plan, offer or ledger row is written; planning gates still apply (409 when ungraded); other farmers are refused (404); input validation (grade split sums to 100, at most 6 scenarios); the planner refactor gives identical plans |
| 2 Profit | `tests/test_feature2_profit.py` | 3 | Profit = ledger settled net − expenses, matched to paise; estimates are never added to profit; idempotent `clientId`; future dates, other farmers' lots and mismatched crops are refused; soft delete |
| 3 Harvest | `tests/test_feature3_harvest.py` | 4 | Pressure maths on a hand-worked example; least-busy day wins, ties go earliest; window over 31 days refused; FPO calendar scoped to its own FPO |
| 4 Cart | `tests/test_feature4_cart.py` | 4 | Rescue-first allocation is optimal and capped by each lot; checkout makes lot-targeted offers that DARE uses only for their lot; checkout re-plans the lot; an empty or already-sent cart returns 409; unverified buyers are refused; closed lots are skipped with a reason; farmers cannot use the cart |
| 5 Finance | `tests/test_feature5_fpo_finance.py` | 3 | Totals equal the ledger; aging buckets; staff can read but cannot export; date ranges validated; farmers are refused; a receipt reversal lowers received money and reopens the receivable |
| 6/7 Offline + performance | `tests/test_feature6_7_offline_performance.py` | 4 | Score weights and renormalisation; bundle returns 304 when unchanged and 200 with a new ETag after a change; bundle is private to the farmer; CORS preflight allows `If-None-Match` |
| 8 Anomalies | `tests/test_feature8_anomaly.py` | 4 | Modified z-score needs 5 or more peers and ignores the buyer's own offer; the scan flags planted patterns; **a confirmed flag leaves the buyer's offer open and the account active**; re-scan keeps the review decision; a clean FPO gets no flags |
| Mobile offline queue | `apps/mobile/src/lib/syncQueue.test.ts` | 5 | Backoff doubles and caps at 30 min; offline stops the flush; 5xx/408/429/401 retry; other 4xx become "Not accepted" with the reason; retry and discard |
| Web | `apps/web/src/test/insights.test.jsx` | (in the 12) | What-if results show the disclaimer and "Not shown"; finance actual vs estimate; alert review needs a note |

## Security review

| Area | Check | Evidence |
|---|---|---|
| Authentication | Every new endpoint needs a signed-in user | Uses existing `current_farmer`, `current_buyer` and `require_roles`; tests call each without a token or with the wrong role |
| Authorisation and tenancy | FPO data scoped by `fpoId`; farmers and buyers see only their own records | `load_case_for` reused for what-if; tests try other FPOs, farmers and buyers |
| Least privilege | Ledger CSV export and anomaly review are admin only | Tests: staff get 403 |
| Input validation | Pydantic limits on every field (amounts, dates, windows, list lengths, note length, IDs); MongoDB `$jsonSchema` validators on new collections | `setup_db` output lists the 4 new collections |
| Idempotency | Offline writes carry `clientId` (unique index) and an Idempotency-Key; cart checkout is one transaction with a status guard | Tests replay the same `clientId` and double checkout |
| Rate limits | What-if 20/min, anomaly scan 6/min (existing limiter) | Router code |
| Injection | No string-built queries; CSV export neutralises cells starting with `= + - @` | Router code (`_csv_safe`) |
| Audit | Cart changes and checkout, CSV export and anomaly reviews write to `audit_logs` | Router code (not asserted in tests) |
| Data honesty | No invented prices, buyers or quantities; estimates labelled; what-if hides unvalidated results | What-if and profit tests |
| Fairness | Scores and flags never change prices, buyers, accounts or payments | Anomaly test checks that the offer and account are unchanged after "confirmed" |
| Privacy | The bundle and profit are farmer-only; FPO performance shows only its own members | Tests |
| External calls | None added: no new network hosts, keys or AI providers | `git diff` adds no HTTP clients or env vars |

## Bugs found by testing and fixed

1. **CORS blocked the offline bundle in browsers.** The Expo web build sends `If-None-Match`, which the CORS
   preflight did not allow, so the browser showed only the cached copy. The farm e2e found it. Fixed in
   `app/main.py` (allow `If-None-Match`, expose `ETag`), with a regression test. Native apps were not affected.
2. Navigation chips on the farm screen were announced to screen readers as radio buttons. They are now buttons.
3. Smaller issues fixed during development: a required-by-accident PATCH field, a wrong import, test assertions.

## Not covered

- Real devices (Android/iOS): the mobile flows were tested through the Expo web build in a Pixel 7 profile.
- Load testing of the what-if endpoint: each scenario is capped at 3 s of solver time, with at most 6 scenarios
  and 20 requests a minute per user.
- Map tiles do not load in the test sandbox (no network access to the tile host). The tests check lists, not
  tiles.
