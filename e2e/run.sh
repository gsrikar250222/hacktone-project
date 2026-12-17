#!/usr/bin/env bash
# Runs both end-to-end checks against a throwaway database.
# Needs: MongoDB replica set on localhost:27017, uv, node, and Playwright's Chromium.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export MONGODB_DB="hr_e2e_$(date +%s)" OTP_DEV_ECHO=true COOKIE_SECURE=false SEED_FPO_ADMIN_PHONE=+919999999999 SUPER_ADMIN_PHONES='["+919777700001"]' \
  PUBLIC_API_URL=http://localhost:8001 LOCAL_STORAGE_DIR="$(mktemp -d)" \
  CORS_ORIGINS='["http://localhost:5173","http://localhost:8081"]'
pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; }
trap cleanup EXIT

cd "$ROOT/apps/api"
uv run python -m scripts.setup_db
uv run python -m scripts.seed
uv run python -m scripts.e2e_fixture
uv run uvicorn app.main:app --port 8001 > /tmp/e2e-api.log 2>&1 & pids+=($!)

cd "$ROOT/apps/mobile"
EXPO_PUBLIC_API_URL=http://localhost:8001 EXPO_OFFLINE=1 npx expo export --platform web --output-dir /tmp/e2e-mobile > /dev/null
python3 -m http.server 8081 --directory /tmp/e2e-mobile > /dev/null 2>&1 & pids+=($!)

cd "$ROOT/apps/web"
VITE_API_URL=http://localhost:8001 npx vite --port 5173 --strictPort > /tmp/e2e-web.log 2>&1 & pids+=($!)

for url in http://localhost:8001/healthz http://localhost:8081 http://localhost:5173; do
  for _ in $(seq 60); do curl -sf "$url" > /dev/null && break; sleep 1; done
done

cd "$ROOT/e2e"
node rescue-flow.mjs
node fpo-web.mjs
node transporter-web.mjs
node admin-web.mjs
node role-dashboards-web.mjs
node fpo-insights-web.mjs
node farm-cart-app.mjs
