# Harvest Rescue AI — Web (apps/web)

An SOS app that connects farmers whose sale has failed with buyers who need produce,
and shows the farmer how much they earn **after** transport and handling costs.

## Run it
```bash
npm install
npm run dev          # http://localhost:5173
npm run build        # production build in dist/
npm run build:single # one self-contained dist/index.html (easy to share)
```

## Pages (HashRouter, works on any static host)
| Route | What it is |
|---|---|
| `#/` | Landing website: animated hero, problem stats, story, how it works, features, live engine sliders, comparison, CTA |
| `#/demo` | **Pitch screen**: Farmer phone + Buyer phone side by side, sharing live state, plus presenter script and event log |
| `#/farmer` | Farmer mobile app: SOS → Telugu voice → photo AI grading + spoilage countdown → radar search → rescue plan → accept (confetti) → auto re-plan on cancellation. Tabs: Home, Prices, Cases |
| `#/buyer` | Buyer mobile app: switch accounts, incoming loads (confirm / cancel), stuck surplus nearby, post capacity |
| `#/dashboard` | FPO web dashboard: KPIs, weekly income chart, live route map, cases table, live activity feed, buyer network |

The English / తెలుగు toggle in the navbar switches the farmer app's language.

## Where things live
```
src/lib/engine.js   DARE engine: net ₹/kg scoring, capacity, grades, spoilage deadline, re-plan
src/lib/data.js     Demo buyers, mandi prices, cases (replace with real data / API)
src/lib/i18n.js     English + Telugu strings (get a native speaker to proof-read)
src/lib/store.jsx   Shared state so all three apps react to the same events
src/components/ui.jsx  Navbar, PhoneFrame, animations (SplitText, Reveal, CountUp, Money), MediaSlot
src/pages/*         Landing, FarmerApp, BuyerApp, Dashboard, Demo
```

## Libraries
React 19 · Vite · Tailwind CSS · Framer Motion (animations) · Recharts (charts) ·
lucide-react (icons) · canvas-confetti · react-router.

## Realistic videos (Higgsfield or Runway)
The hero and the "On the ground" grid play realistic clips from `public/media/`. Until a clip exists the
animated illustration is shown, so the site always works.

Slots: `hero` (aerial tomato fields, Madanapalle), `harvest` (hands picking tomatoes), `mandi` (crates at the market yard),
`sorting` (cooperative packhouse grading), `produce` (slow-motion vegetables). The prompts live in `scripts/generate-videos.mjs`.

**Make the raw clips** (either way, save them to `apps/web/media-src/<slot>.mp4`, which is git-ignored):
- Higgsfield: paste each prompt from `scripts/generate-videos.mjs`, 16:9, 1080p, ~8 s, then download into `media-src/`.
- Runway: add credits at https://dev.runwayml.com, put `RUNWAYML_API_SECRET` in `.env` (git-ignored), then
  `npm run videos` (all) or `npm run videos -- hero` (one). Defaults: `veo3.1`, 1920×1080, 8 s (`RUNWAY_MODEL`, `RUNWAY_RATIO`, `RUNWAY_DURATION`).

**Make them web-ready:** `npm run videos:optimize` (needs ffmpeg). It writes a silent, faststart H.264 MP4
(~2–5 MB) and a JPEG poster per slot to `public/media/`. Commit those and push; Render redeploys `main`.

On the page, videos load only near the viewport, pause off-screen, and visitors with reduced motion or data saver
see the still poster instead.

## What is simulated (swap for real in the backend)
- Telugu speech → Web Speech API (`te-IN`) or Bhashini / Whisper
- Photo grading → a vision model (e.g. MobileNet / YOLO trained on tomato grades)
- Mandi prices → AGMARKNET via data.gov.in API
- Engine → keep the same inputs/outputs in FastAPI; use OR-Tools MILP when adding per-truck costs
- Shared store → FastAPI + websockets, or Firebase / Supabase realtime

All buyer names, prices and case numbers in the app are demo data.
