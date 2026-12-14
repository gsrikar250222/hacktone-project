# Harvest Rescue AI — Frontend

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

## Higgsfield AI media
`<MediaSlot>` in `src/components/ui.jsx` is the drop-in point for Higgsfield visuals.
Each slot has a `prompt` attribute with the scene to generate. Put the file in `public/media/`
and pass `src="/media/hero.mp4"` (the hero already has its prompt written).

## What is simulated (swap for real in the backend)
- Telugu speech → Web Speech API (`te-IN`) or Bhashini / Whisper
- Photo grading → a vision model (e.g. MobileNet / YOLO trained on tomato grades)
- Mandi prices → AGMARKNET via data.gov.in API
- Engine → keep the same inputs/outputs in FastAPI; use OR-Tools MILP when adding per-truck costs
- Shared store → FastAPI + websockets, or Firebase / Supabase realtime

All buyer names, prices and case numbers in the app are demo data.
