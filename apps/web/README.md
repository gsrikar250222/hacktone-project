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

## What is simulated (swap for real in the backend)
- Telugu speech → Web Speech API (`te-IN`) or Bhashini / Whisper
- Photo grading → a vision model (e.g. MobileNet / YOLO trained on tomato grades)
- Mandi prices → AGMARKNET via data.gov.in API
- Engine → keep the same inputs/outputs in FastAPI; use OR-Tools MILP when adding per-truck costs
- Shared store → FastAPI + websockets, or Firebase / Supabase realtime

All buyer names, prices and case numbers in the app are demo data.
