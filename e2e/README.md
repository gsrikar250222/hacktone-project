# End-to-end checks

Playwright scripts that drive the real apps against a local API and a throwaway database:

- `rescue-flow.mjs`: two phones (mobile web build). A farmer signs up, reports a failed sale with a photo, sees
  ₹7,836 against ₹3,000 at the mandi (the API's default CP-SAT solver; the old browser greedy engine gave ₹7,656)
  and accepts; the buyer "Namma HoReCa Supply" cancels; the farmer's phone must show the new plan within 5 seconds.
- `fpo-web.mjs`: an FPO admin signs in on the web, opens a case and the inputs behind its plan, the buyer
  network, analytics and settings, and the content pages.
- `transporter-web.mjs`, `admin-web.mjs`: the transporter portal and the super admin console.
- `fpo-insights-web.mjs`: at desktop and phone width, an FPO admin runs a what-if on a real lot (checks that no
  plan is saved), then opens Finance, the harvest calendar and farmer performance, and runs an anomaly scan.
- `farm-cart-app.mjs`: a farmer adds a cost online, adds another **while offline**, syncs it from the sync status
  screen, plans a harvest and sees their performance. A buyer adds a lot to the cart and checks out, which
  creates a lot-specific offer.

```bash
docker run -d --name mongo -p 27017:27017 mongo:8 --replSet rs0
docker exec mongo mongosh --quiet --eval 'rs.initiate()'
cd e2e && npm install && npx playwright install chromium && ./run.sh
```

Set `CHROMIUM_PATH` to use a Chromium already on the machine instead of the downloaded one.

`run.sh` uses dev-only settings (`OTP_DEV_ECHO=true`, console SMS) that the API refuses in production.
CI runs the same script in the `e2e` job.
