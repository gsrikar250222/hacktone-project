# Harvest Rescue AI

SOS platform for farmers whose produce sale has failed. The DARE engine (Dynamic Agricultural
Recovery Engine) splits a stuck lot across verified buyers to maximise the farmer's **net** income
after transport and handling, and re-plans automatically when a buyer cancels.

Live site: https://harvest-rescue-ai.onrender.com

## Monorepo layout
```
apps/web         React 19 + Vite website, live demo, FPO dashboard (deployed to Render static site)
apps/api         Python FastAPI + Beanie (MongoDB) API and DARE engine        (Phase 2)
apps/mobile      Expo (React Native + TypeScript) farmer & buyer app          (Phase 4)
packages/shared  TypeScript types generated from the API's OpenAPI schema     (Phase 3)
```

npm workspaces cover `apps/web` and `packages/*`. `apps/mobile` installs on its own so the
web deploy stays small; `apps/api` is Python.

## Web: run locally
```bash
npm install
npm run dev            # http://localhost:5173
npm run build          # production build into ./dist (what Render serves)
npm run videos         # Runway marketing clips (needs apps/web/.env, see apps/web/README.md)
```

## Deploy
Render static site `harvest-rescue-ai` auto-deploys `main` with build command
`npm ci && npm run build` and publish directory `dist`. The root `build` script builds
`apps/web` straight into `./dist`, so those settings are unchanged by the monorepo move.

See `apps/web/README.md` for the web app's pages and media pipeline.
