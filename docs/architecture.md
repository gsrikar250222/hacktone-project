# Architecture

```
 Farmer phone (Expo)        Buyer phone (Expo)        FPO staff (web)
        │  REST + WS              │                         │
        └──────────────┬──────────┴─────────────────────────┘
                       ▼
             FastAPI API (Render, Docker) ── Expo push / SMS (MSG91, Twilio) / WhatsApp Cloud API
                │   │      │
                │   │      └── S3-compatible bucket (voice notes, photos; signed URLs only)
                │   └── STT (Whisper-compatible / Bhashini), Claude vision (grading), OSRM / ORS (road km)
                ▼
         MongoDB Atlas  ◄── worker: nightly AGMARKNET sync (data.gov.in)
```

## Rescue flow
1. **Report.** `POST /uploads/voice` returns the transcript suggestion. `POST /uploads/photo` returns the
   grade suggestion. `POST /cases` creates the case with the farmer-checked text and grade, and the signed
   upload tokens.
2. **Baseline.** This is the latest stored modal price at the FPO's baseline mandi, minus the commission
   deduction. If no price is stored, the case stays `draft`: no baseline is ever guessed.
3. **Plan.** `POST /cases/{id}/plan` gathers verified, active buyers whose offers are still valid and have
   spare capacity. It gets road distances (haversine fallback per offer) and runs DARE (greedy, or the
   OR-Tools MILP with per-truck costs). The plan is saved as a new version with an `inputsSnapshot`.
4. **Accept.** Each buyer's capacity is reserved atomically and shipments are created. Buyers are notified
   by push, in-app, and WhatsApp when it is configured.
5. **Cancel.** A buyer cancels, which releases capacity and triggers a re-plan. The new version goes to
   the farmer's phone over WebSocket and push, and the old version is marked `superseded`, never deleted.
6. **Deliver and pay.** Delivery proof, then payment records. Every state change is written to
   `audit_logs`.

## WhatsApp channel

Farmers, buyers, transporters and FPO staff can do their routine work on WhatsApp (Meta Cloud API, official
only). The channel is a client of this API: each message is handled by `app/whatsapp/` and turned into the same
HTTP calls the apps make, in-process and as the linked user, so no rule is implemented twice. Linking a number
needs an SMS or in-app code; roles are never granted from the chat; FPO high-risk actions need a fresh SMS code.
Details: [whatsapp.md](whatsapp.md).

## Realtime
Each API instance has an in-memory hub with rooms (`user:`, `fpo:`, `buyer:`, `case:`, `admin`). Events are
also inserted into `realtime_events`, and a change stream on that collection relays them to every other
instance. In local two-phone runs, a buyer cancel reached the farmer's screen in 70 to 120 ms; the acceptance target
is under 5 s.

## Security
- Phone OTP: HMAC-hashed codes, 5-minute TTL, 5 attempts, per-phone and per-IP rate limits.
- Tokens: 15-minute JWT access tokens. Refresh tokens rotate, and reuse revokes the whole family (web uses
  an httpOnly cookie; mobile uses SecureStore).
- Role-based access (farmer, buyer, fpo_staff, fpo_admin, super_admin) plus row-level checks on every case.
- Uploads: type, size and magic-byte checks; private storage; links expire.
- Production refuses to start with dev secrets, dev OTP echo, console SMS, wildcard CORS or in-memory storage.

## Observability
JSON logs with request ids (`X-Request-ID`), an access log without query strings, optional Sentry with
request bodies, cookies and auth headers removed, and `/healthz` and `/readyz` (MongoDB ping).
