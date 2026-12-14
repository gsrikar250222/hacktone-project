# End-to-end checks

Two Playwright scripts that drive the real apps against a local API and a throwaway database:

- `rescue-flow.mjs`: two phones (mobile web build). A farmer signs up, reports a failed sale with a photo, sees
  ₹7,656 against ₹3,000 at the mandi and accepts; the buyer "Namma HoReCa Supply" cancels; the farmer's phone must
  show the new ₹7,440 plan within 5 seconds.
- `fpo-web.mjs`: an FPO admin signs in on the web, opens a case and the inputs behind its plan, the buyer
  network, analytics and settings, and the content pages.

```bash
docker run -d --name mongo -p 27017:27017 mongo:8 --replSet rs0
docker exec mongo mongosh --quiet --eval 'rs.initiate()'
cd e2e && npm install && npx playwright install chromium && ./run.sh
```

Set `CHROMIUM_PATH` to use a Chromium already on the machine instead of the downloaded one.

`run.sh` uses dev-only settings (`OTP_DEV_ECHO=true`, console SMS) that the API refuses in production.
CI runs the same script in the `e2e` job.
