# Panta Mitra (పంట మిత్ర)

<img src="apps/web/public/brand/panta-mitra-logo-360.webp" alt="Panta Mitra – Your Friend for Every Harvest" width="220" />

*Your Friend for Every Harvest.* Panta Mitra is the product (formerly "Harvest Rescue AI"); DARE is the recovery
engine inside it. Brand assets live in `apps/web/public/brand/` and `apps/mobile/assets/images/`, cut from the
supplied print PDF without redrawing; small icons use a round crop of the logo's field-and-sun scene.

SOS platform for farmers whose produce sale has failed. A farmer reports the lot by voice and photo. The
DARE engine (Dynamic Agricultural Recovery Engine) then splits the lot across verified buyers to get the
farmer the most **net** income after transport and handling. It compares that against dumping at the
local mandi, and re-plans within seconds when a buyer cancels.

Live site: https://capable-darkturquoise-otter-17.hostingersite.com (Hostinger, built from GitHub; see docs/deploy-hostinger.md)

**Ground rule:** the app never invents buyers, prices, capacity or availability. Every plan stores a snapshot of
the offers, mandi price, distances and cost settings it used. When nothing beats the mandi, it says
"No feasible recovery plan".

## Farm, buyer and FPO tools (beyond the rescue flow)
All deterministic and local, with no external APIs or AI providers. See [docs/feature-expansion.md](docs/feature-expansion.md).

- **What-if simulator**: re-runs DARE on a lot's real offers with a change (wait, regrade, a buyer drops out). Nothing is saved.
- **Farm money**: farmers add costs and see profit from actual settlements, with break-even ₹/kg. Estimates are kept apart.
- **Harvest calendar**: suggests the harvest day with the least FPO supply pressure, plus "sell by" times and the mandi trend.
- **Buyer cart**: one truck's capacity is spread over several lots, rescue-first, and checkout sends one offer per lot.
- **FPO finance**: P&L from the ledger, receivables aging, by crop, buyer and month, and a CSV ledger export.
- **Offline farmer mode**: records save on the phone, sync with retry and idempotency, and a sync status screen.
- **Farmer performance**: a transparent, guidance-only score with every part shown.
- **Anomaly alerts**: robust statistics and rules flag patterns for an FPO admin to review. Nothing is penalised automatically.

## Monorepo layout
```
apps/web         React 19 + Vite: website and the farmer, buyer, FPO, transporter and admin dashboards (Hostinger)
apps/api         Python FastAPI + Beanie (MongoDB): REST + WebSocket API, DARE engine, worker
apps/mobile      Expo (React Native + TypeScript): farmer and buyer app, English + Telugu, offline-first
packages/shared  TypeScript types generated from the API's OpenAPI schema
e2e              Playwright end-to-end checks (rescue flow, FPO web, admin, transporter, FPO insights, farm + cart)
```
npm workspaces cover `apps/web` and `packages/*`. `apps/mobile` and `e2e` install on their own, and
`apps/api` is Python (managed with uv).

## Run everything locally
```bash
# 1. MongoDB 8 as a one-node replica set (change streams power realtime across API instances)
docker run -d --name mongo -p 27017:27017 mongo:8 --replSet rs0
docker exec mongo mongosh --quiet --eval 'rs.initiate()'

# 2. API on :8000
cd apps/api && cp .env.example .env      # dev defaults work with no keys
uv sync
uv run python -m scripts.setup_db         # collections, validators, indexes
uv run python -m scripts.seed             # local/test only: sample FPO, buyers, prices, cases (all isDemo); never on production
uv run uvicorn app.main:app --reload

# 3. Web on :5173 (talks to the API when VITE_API_URL is set)
cd apps/web && echo 'VITE_API_URL=http://localhost:8000' > .env.local && npm install && npm run dev

# 4. Mobile (Expo Go, or `npm run web` in a browser)
cd apps/mobile && npm install && EXPO_PUBLIC_API_URL=http://<your LAN IP>:8000 npx expo start
```
With `OTP_DEV_ECHO=true` (dev only), the login code comes back in the API response and the apps fill it in.
Set `SEED_FPO_ADMIN_PHONE` before seeding to make your own number the demo FPO's admin.

## Environment
- API: `apps/api/.env.example` lists every variable: MongoDB, auth secrets, SMS/WhatsApp, data.gov.in,
  S3 storage, speech-to-text, photo grading, routing, Sentry. Every provider is off by default and has a mock.
- Web: `VITE_API_URL` (build time; `apps/web/.env.production` holds the live API). Without it the dashboards say the site is not connected.
- Mobile: `EXPO_PUBLIC_API_URL`. EAS build profiles are in `apps/mobile/eas.json`.

Secrets live only in a local `.env` or in Render env vars, never in git.

## Tests
```bash
npm run lint && npm test -w @harvest/web               # web lint + Vitest
npm run check -w @harvest/shared                       # shared types match the API
cd apps/api && uv run ruff check . && uv run pytest    # API: engine parity, DB, auth, realtime, integrations
cd apps/mobile && npx tsc --noEmit && npm test       # types + offline sync queue unit tests
cd e2e && npm install && ./run.sh                      # end to end (see e2e/README.md)
cd apps/api && uv run python -m scripts.restore_drill --build-source   # backup → restore drill
```
CI (`.github/workflows/ci.yml`) runs all of these on every pull request, including the Docker build.

## Deploy
- **Live site today:** `render.yaml` is the Render static site `harvest-rescue-ai`. It auto-deploys `main`
  with `npm ci && npm run build`, publishing `dist`. Merging never creates new paid services.
- **Full stack:** `render.production.yaml` is a Blueprint for the API (Docker), the background worker
  (nightly AGMARKNET price sync, plus lifecycle jobs every 30 s: confirmation lapses, expiry, auto-acknowledge,
  outbox retries; required for a pilot) and the web site. In Render, go to New, then Blueprint, and use the path
  `render.production.yaml`. Fill in the `sync: false` values (Atlas connection string, provider keys), run
  `python -m scripts.setup_db` once from the API shell, then set the web's `VITE_API_URL`.

More detail: `apps/api/README.md` (API, data model, integrations), `apps/mobile/README.md`,
`apps/web/README.md`, `docs/architecture.md`, `docs/pilot-review.md` (lifecycle, money, jobs, restore drill,
open legal questions).
