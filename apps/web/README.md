# Panta Mitra — Web (apps/web)

An SOS app that connects farmers whose sale has failed with buyers who need produce,
and shows the farmer how much they earn **after** transport and handling costs.

## Run it
```bash
npm install
npm run dev          # http://localhost:5173
npm run build        # production build in dist/
npm run build:single # one self-contained dist/index.html (easy to share)
```

## Configuration
The API base URL is a build-time variable: `VITE_API_URL`. Production builds read it from `.env.production`
(the live Render API); `npm run dev` reads `.env` (copy `.env.example`). Every number on every page comes
from the API. There is no sample data in the web app; without an API the dashboards say the site is not connected.
Hosting on Hostinger: see `docs/deploy-hostinger.md`.

## Pages (HashRouter, works on any static host)
| Route | What it is |
|---|---|
| `#/` | Landing website, with live platform counters from `/api/v1/public/impact` |
| `#/login` | Phone OTP sign-in; sends each role to its dashboard (`#/app` does the same) |
| `#/farmer` | Farmer dashboard: set-up, money received / owed / profit, report a lot, accept a rescue plan, mandi prices, harvests, notifications |
| `#/buyer` | Buyer dashboard: set-up, loads to confirm or cancel, stuck lots nearby with offers, capacity offers, payments, reliability |
| `#/dashboard`, `#/fpo/*` | FPO staff dashboard and tools |
| `#/admin` | DARE super admin console |
| `#/transporter`, `#/map`, `#/lot/:caseNo`, `#/receipt/:id` | Transporter portal, rescue map, public lot page, receipts |

## Where things live
```
src/lib/api.js         API client (in-memory access token, refresh cookie, idempotent writes)
src/lib/auth.jsx       Signed-in user; src/lib/roles.js maps each role to its dashboard
src/lib/labels.js      Display labels and money formatting
src/components/        Navbar/footer/animations (ui.jsx), dashboard layout (portal.jsx), loading/empty/error states (states.jsx)
src/pages/*            Landing, Login, FarmerHome, BuyerHome, Onboarding, Dashboard (FPO), Fpo*, Admin, Transporter, Trust, Info
```

## Libraries
React 19 · Vite · Tailwind CSS · Framer Motion (animations) · Recharts (charts) ·
lucide-react (icons) · canvas-confetti · react-router.

## Realistic videos with Runway
The hero and the "On the ground" section play real-camera-style clips from `public/media/`.
Until a clip exists, the animated illustration is shown, so the site always works.

1. Create a project and add credits at https://dev.runwayml.com
2. Create an API key there, copy `.env.example` to `.env` and paste the key (`.env` is git-ignored — never commit it)
3. `npm run videos` (all 5 clips) or `npm run videos -- hero` (one clip)
4. `git add public/media && git commit -m "Add videos" && git push` → Render redeploys automatically

Clips: `hero.mp4` (aerial tomato fields at sunrise), `harvest.mp4` (hands picking tomatoes), `mandi.mp4` (loading crates at market),
`sorting.mp4` (processing conveyor), `produce.mp4` (slow-motion vegetables). Prompts live in `scripts/generate-videos.mjs`.
Default model is `veo3.1` at 1920×1080, 8 s; change with `RUNWAY_MODEL`, `RUNWAY_RATIO`, `RUNWAY_DURATION` in `.env`.
Each clip costs Runway credits; existing files are skipped.

## Notes on the backend
- Telugu speech → Web Speech API (`te-IN`) or Bhashini / Whisper
- Photo grading → a vision model (e.g. MobileNet / YOLO trained on tomato grades)
- Mandi prices → AGMARKNET via data.gov.in API
- Engine → keep the same inputs/outputs in FastAPI; use OR-Tools MILP when adding per-truck costs
- Shared store → FastAPI + websockets, or Firebase / Supabase realtime

