# Deploying the web app on Hostinger

The website (apps/web) is a static Vite build. Hostinger builds it from GitHub on every push to `main`.
The API stays on Render (`https://pantamitra-api-r005.onrender.com`) with the database on MongoDB Atlas.

## Build settings (hPanel → Websites → your site → Deployments / Build settings)

| Setting | Value |
|---|---|
| Repository / branch | the repo Hostinger is connected to, branch `main` |
| Framework preset | Vite (or "Other") |
| Node version | 20 or 22 |
| Install command | `npm ci` |
| Build command | `npm run build` |
| Output directory | `dist` |
| Environment variable (optional) | `VITE_API_URL=https://pantamitra-api-r005.onrender.com` |

`VITE_API_URL` already has this value in `apps/web/.env.production`, so the build works without setting it.
Set it in Hostinger only to point the site at a different API. It is public (it ends up in the browser
JavaScript), so never put a key or password in any `VITE_` variable.

`apps/web/public/.htaccess` is copied into the build. It forces HTTPS, sends any unknown path to
`index.html` (single-page app fallback; the app also uses `#/` URLs, so links work even without it),
caches the hashed assets for a year and keeps `index.html` fresh.

## Checklist before going live

1. **CORS on the API.** In Render → `pantamitra-api` → Environment, set `CORS_ORIGINS` to a JSON list that
   includes the exact site origin, for example
   `["https://capable-darkturquoise-otter-17.hostingersite.com"]` (add your own domain when you connect one,
   with and without `www` if you use both). Save; Render redeploys. Without this, sign-in and every dashboard
   fail with "Cannot reach the server".
2. **QR links.** Set `PUBLIC_WEB_URL` on Render to the same site origin, so lot QR codes open this site.
3. **Rotate leaked secrets.** Change the MongoDB Atlas database user's password and the data.gov.in API key,
   then update `MONGODB_URI` and `DATA_GOV_API_KEY` on Render (and in the PC price-sync `.env`).
4. **SMS sign-in.** `SMS_PROVIDER` must be `msg91` or `twilio` with real keys; production refuses console OTP.
5. **Admin phone.** `SUPER_ADMIN_PHONES` holds the phone numbers that become DARE admins on first sign-in.
6. **Mandi prices.** data.gov.in blocks Render, so prices come from the price sync on the office PC
   (`pantamitra-sync`). Until it runs, the farmer dashboard says prices are not updated yet.
7. **Cold starts.** Render's free plan sleeps after ~15 idle minutes; the first request then takes up to a
   minute and the dashboards say so. `.github/workflows/keep-awake.yml` pings `/healthz`; a paid plan removes it.
8. **Own domain (recommended).** Put the site on `your-domain.in` and the API on `api.your-domain.in`
   (Render custom domain). Same-site cookies keep people signed in after a page reload on Safari and iPhone,
   which block the sign-in cookie of an API on a different site (`onrender.com`).
9. **Clean test data.** The live database has a "Smoke Test FPO" that new farmers can pick when they sign up.
   Rename or remove it from the DARE admin console (FPOs tab) before inviting real farmers.

## After each deploy

- Open the site, check the landing page loads and the "Sign in" button opens the phone sign-in.
- Sign in as FPO staff → `#/dashboard`, as a farmer → `#/farmer`, as a buyer → `#/buyer`, as admin → `#/admin`.
- Open `https://<site>/some/unknown/path`: it should show the app's "not found" page, not a server 404.
