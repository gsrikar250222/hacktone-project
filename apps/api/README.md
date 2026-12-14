# Harvest Rescue AI — API (apps/api)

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
uv run python -m scripts.seed             # demo data from apps/web/src/lib/data.js (isDemo: true)
uv run uvicorn app.main:app --reload      # http://localhost:8000/docs
```

## Tests
```bash
uv run pytest            # engine parity + DB tests (DB tests skip if Mongo is not running)
uv run ruff check .
```
`TEST_MONGODB_URI` points the DB tests at another server. Each test uses a throw-away database.

## DARE engine (`app/engine`)
* `greedy.py` — line-for-line port of `apps/web/src/lib/engine.js` with JS-identical rounding.
  `tests/test_engine_parity.py` compares the full output against the JS engine on the demo data and
  120 extra scenarios (1000 kg → net ₹7,656 vs ₹3,000 baseline; ₹7,440 after Namma HoReCa Supply cancels).
  If `engine.js` changes, regenerate the fixture: `node apps/api/tests/fixtures/gen_js_fixture.mjs > apps/api/tests/fixtures/js_engine_demo.json`.
* `milp.py` — OR-Tools MILP mode (`solver="ortools"`): whole trucks of `vehicleCapacityKg`, `truckFixedCost` per trip.
  Always computes the greedy plan too and returns whichever nets the farmer more; falls back to greedy on any solver problem.

## Database (`harvest_rescue`)
`app/models/documents.py` defines all 14 collections (users, farmers, buyers, buyer_offers, fpos,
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

## Endpoints so far
`GET /healthz`, `GET /readyz`, `POST /api/v1/engine/preview`, `GET /api/v1/prices`,
`GET /api/v1/public/impact`. Auth, farmer, buyer and FPO routes arrive in Phase 3+.

## Deploy (Render)
Web Service, runtime Docker, root directory `apps/api`, health check `/healthz`.
Env vars: `MONGODB_URI` (Atlas connection string — only in Render), `MONGODB_DB`, `ENV`, `CORS_ORIGINS`.
