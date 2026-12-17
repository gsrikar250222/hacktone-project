# Panta Mitra — API (apps/api), with the DARE recovery engine

Python 3.12+ · FastAPI · Beanie 2 (async ODM on PyMongo's async driver, the successor to Motor) ·
Pydantic v2 · MongoDB (Atlas in staging/production) · Google OR-Tools.

## Run locally
```bash
cd apps/api
uv sync                                   # installs runtime + dev deps into .venv
docker run -d --name mongo -p 27017:27017 mongo:8 --replSet rs0
docker exec mongo mongosh --eval 'rs.initiate()'   # replica set → change streams work locally
cp .env.example .env
uv run python -m scripts.setup_db         # collections + $jsonSchema validators + indexes
uv run python -m scripts.seed             # demo data from apps/api/tests/fixtures/js_engine/data.js (isDemo: true)
uv run uvicorn app.main:app --reload      # http://localhost:8000/docs
```

## Tests
```bash
uv run pytest            # engine parity + DB tests (DB tests skip if Mongo is not running)
uv run ruff check .
```
`TEST_MONGODB_URI` points the DB tests at another server. Each test uses a throw-away database.

## DARE engine (`app/engine`)
* `greedy.py` — line-for-line port of `apps/api/tests/fixtures/js_engine/engine.js` with JS-identical rounding.
  `tests/test_engine_parity.py` compares the full output against the JS engine on the demo data and
  120 extra scenarios (1000 kg → net ₹7,656 vs ₹3,000 baseline; ₹7,440 after Namma HoReCa Supply cancels).
  If `engine.js` changes, regenerate the fixture: `node apps/api/tests/fixtures/gen_js_fixture.mjs > apps/api/tests/fixtures/js_engine_demo.json`.
* `milp.py` — OR-Tools MILP mode (`solver="ortools"`): whole trucks of `vehicleCapacityKg`, `truckFixedCost` per trip.
  Always computes the greedy plan too and returns whichever nets the farmer more; falls back to greedy on any solver problem.

## Database (`harvest_rescue`)
`app/models/documents.py` defines the collections, including `farm_expenses`, `harvest_plans`, `buyer_carts` and
`anomaly_flags` (see `docs/feature-expansion.md`). The original 14 are (users, farmers, buyers, buyer_offers, fpos,
rescue_cases, rescue_plans, shipments, payments, transporters, mandi_prices, notifications, audit_logs,
otp_sessions) plus `counters` for HR-xxxx case numbers. Every document has `createdAt`/`updatedAt`,
locations are GeoJSON Points (`[lng, lat]`) with 2dsphere indexes, TTL indexes on `buyer_offers.validUntil`,
`notifications` (90 days) and `otp_sessions.expiresAt`. `mandi_prices` is a time-series collection.

`scripts/setup_db.py` turns each Pydantic model into a MongoDB `$jsonSchema` validator
(`app/schema_validation.py`), so the database enforces the same rules as the API. MongoDB does not allow
validators on time-series collections; `mandi_prices` is validated by Pydantic before insert.

## Plans are versioned and traceable (`app/services/plans.py`)
* Each plan is a new `rescue_plans` document (v1, v2 …); older proposals become `superseded`, accepted
  ones stay `accepted`. A unique `(caseId, version)` index gives optimistic locking.
* `inputsSnapshot` stores the lot, every offer used (price, remaining kg, validity, last update), each
  distance, the FPO's cost settings and the mandi record the baseline came from.
* The baseline is the latest stored modal price at the FPO's baseline market minus the mandi deduction
  (demo: Madanapalle ₹4/kg − ₹1 = ₹3/kg). No stored price → no plan; nothing is invented.
* Only open, unexpired offers from verified, active buyers are used. No candidates → `feasible: false`
  and the case becomes `no_feasible_plan`.
* Accepting is idempotent and atomically reserves offer capacity; a buyer cancelling releases it and
  creates the next version with `trigger: buyer_cancelled`.

## Auth & roles
* `POST /api/v1/auth/otp/request` → 6-digit code by SMS (HMAC-hashed, 5-minute TTL, 5 tries). Rate limits:
  5 codes/phone/hour and 30/IP/hour, stored in MongoDB so they hold across instances.
* `POST /api/v1/auth/otp/verify` → 15-minute JWT access token + 30-day refresh token. Web gets the refresh
  token as an httpOnly `Secure; SameSite=None` cookie scoped to `/api/v1/auth`; mobile (`X-Client: mobile`)
  gets it in the body for secure storage.
* `POST /api/v1/auth/refresh` rotates the refresh token; re-using an old one revokes the whole session family.
* Roles: `farmer`, `buyer`, `fpo_admin`, `fpo_staff`, `super_admin`. New users have no role until onboarding.
  `SUPER_ADMIN_PHONES` promotes listed numbers on first login. Every route checks the role and, for cases,
  row ownership (farmer → own cases, FPO staff → their FPO, super admin → all).
* Every state change writes to the append-only `audit_logs` collection.
* `ENV=production` refuses to start with default secrets, the console SMS sender or `OTP_DEV_ECHO`.

## Endpoints
Public: `GET /healthz`, `GET /readyz`, `POST /api/v1/engine/preview`, `GET /api/v1/prices`,
`GET /api/v1/public/impact`, `GET /api/v1/fpos`.
Me: `GET/PATCH /api/v1/me`, `POST /api/v1/me/onboarding/farmer`, `POST /api/v1/me/onboarding/buyer`.
Farmer: `POST/GET /api/v1/cases`, `GET /api/v1/cases/{id}`, `PATCH /api/v1/cases/{id}/grade`,
`POST /api/v1/cases/{id}/plan`, `POST /api/v1/cases/{id}/plans/{v}/accept`.
FPO: `GET /api/v1/fpo/overview|cases|buyers|farmers|transporters|reports.csv`, `POST /api/v1/fpo/buyers/{id}`
(verify/suspend), `GET/PUT /api/v1/fpo/settings`.
Uploads: `POST /api/v1/uploads/voice|photo` (before a case exists; returns a signed upload token that
`POST /api/v1/cases` takes back as `voiceToken` / `photoTokens`), `POST /api/v1/cases/{id}/voice|photos`,
`PATCH /api/v1/cases/{id}/transcript`.
Realtime: `WS /ws` (first message `{"type":"auth","token":...}`).
What-if: `POST /api/v1/cases/{id}/what-if` (farmer own lot, FPO roles, super admin; nothing saved).
Farm (farmer only): `POST/GET /api/v1/farm/expenses`, `PATCH/DELETE /api/v1/farm/expenses/{id}`,
`GET /api/v1/farm/profit`, `POST/GET /api/v1/farm/harvests`, `PATCH /api/v1/farm/harvests/{id}`,
`GET /api/v1/farm/performance`, `GET /api/v1/farm/offline-bundle` (ETag, 304 on `If-None-Match`).
Buyer cart: `GET /api/v1/buyer/cart`, `PUT/DELETE /api/v1/buyer/cart/items/{caseId}`, `PUT /api/v1/buyer/cart/capacity`,
`POST /api/v1/buyer/cart/checkout`, `GET /api/v1/buyer/cart/history`.
FPO insights: `GET /api/v1/fpo/finance/summary`, `GET /api/v1/fpo/finance/export.csv` (admin),
`GET /api/v1/fpo/harvest-calendar`, `GET /api/v1/fpo/farmers/performance`, `GET /api/v1/fpo/farmers/{id}/performance`,
`POST /api/v1/fpo/anomalies/scan`, `GET /api/v1/fpo/anomalies`, `POST /api/v1/fpo/anomalies/{id}/review` (admin).
Full request and response schemas: `packages/shared/openapi.json`; design notes: `docs/feature-expansion.md`.

## Integrations (`app/integrations`)
Every provider sits behind a small interface with a no-network default and a test double, so the app runs
with no keys at all. Keys go only in env vars (see `.env.example`).

| What | Default | Real providers | Notes |
|---|---|---|---|
| Mandi prices | seed data | AGMARKNET on data.gov.in (`DATA_GOV_API_KEY`) | `python -m app.worker run` syncs nightly; `sync-prices` once. Bad rows are skipped, duplicates ignored, `source` + `ingestedAt` stored |
| SMS | console (dev only) | MSG91, Twilio | OTP goes through MSG91's OTP API (DLT template) |
| WhatsApp | off | Meta WhatsApp Cloud API | buyers get the `new_load` template |
| Push | Expo push | — | no key needed |
| Files | local disk | any S3-compatible bucket | private objects, signed URLs only; type, size and magic-byte checks |
| Speech-to-text | off | Whisper-compatible endpoint, Bhashini ASR | the transcript is a suggestion; `transcriptSource` records provider and whether the farmer edited it |
| Photo grading | off | Claude vision (`GRADING_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`) | structured JSON output; model + confidence saved; a farmer correction keeps the model's own split in `aiGrade.suggested` |
| Road distance | haversine × road factor | OSRM, OpenRouteService | any gap falls back to haversine; each plan records `distanceMethods` per offer |

When a provider is down the request still works: no transcript, no AI grade, or a haversine distance.
None of them can invent a price, a buyer or a distance that is not real.

Shared TypeScript types: `npm run gen -w @harvest/shared` regenerates `packages/shared` from this API;
a test fails if they are stale.

## Deploy (Render)
Web Service, runtime Docker, root directory `apps/api`, health check `/healthz`.
Env vars: `MONGODB_URI` (Atlas connection string — only in Render), `MONGODB_DB`, `ENV`, `CORS_ORIGINS`,
`JWT_SECRET` and `OTP_PEPPER` (long random strings), `SMS_PROVIDER`, `SUPER_ADMIN_PHONES` (JSON list).
`SEED_FPO_ADMIN_PHONE` (seed only) makes that number the demo FPO's admin. Provider keys from
`.env.example` as needed. Background worker: same image, start command `python -m app.worker run`.
