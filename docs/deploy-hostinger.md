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
4. **Google sign-in (the only sign-in on the website).**
   1. Open https://console.cloud.google.com/ → pick or create a project → **APIs & Services → OAuth consent
      screen**: User type *External*, app name "Panta Mitra", your support email, then **Publish app**
      (only the basic email/profile scopes are used, so no Google review is needed).
   2. **APIs & Services → Credentials → Create credentials → OAuth client ID** → Application type
      **Web application**. Under **Authorised JavaScript origins** add
      `https://capable-darkturquoise-otter-17.hostingersite.com` (and your own domain later, plus
      `http://localhost:5173` for local work). No redirect URI is needed (popup sign-in).
   3. Copy the **Client ID** (`…apps.googleusercontent.com`; it is public, not a secret). On Render →
      `pantamitra-api` → Environment set `GOOGLE_CLIENT_ID` to it, `AUTH_PHONE_OTP_ENABLED` to `false`, and
      `SUPER_ADMIN_EMAILS` to a JSON list of the Google accounts that become DARE admins, e.g.
      `["you@gmail.com"]`. The website reads the client ID from the API, so Hostinger needs no change.
   New users pick Farmer or Buyer after their first Google sign-in, then add their mobile number, village and
   FPO (farmers) or business details (buyers). FPO admins sign in with Google too; a DARE admin gives them the
   FPO role in the admin console.
5. **SMS (optional now).** With phone sign-in off, SMS is not needed to log in. Set `SMS_PROVIDER`
   (`msg91`/`twilio`) only if you turn phone sign-in back on for the mobile app.
5a. **Online payments (Cashfree).** On Render set `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY` and
   `CASHFREE_ENV` (`test` now, `production` after Cashfree activates your live account, with the live keys).
   Set `PUBLIC_API_URL` to the API's https URL: Cashfree sends payment webhooks to
   `<PUBLIC_API_URL>/api/v1/payments/cashfree/webhook`. In the Cashfree dashboard → Developers → Webhooks,
   add that URL too (Payment events, latest version). Never put the secret key in git, in `VITE_` variables
   or in chat; if it was shared anywhere, regenerate it in Cashfree and update Render.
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

- Open the site, check the landing page loads and the "Sign in" button shows "Continue with Google".
- Sign in as FPO staff → `#/dashboard`, as a farmer → `#/farmer`, as a buyer → `#/buyer`, as admin → `#/admin`.
- Open `https://<site>/some/unknown/path`: it should show the app's "not found" page, not a server 404.
