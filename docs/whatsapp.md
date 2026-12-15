# Panta Mitra on WhatsApp

WhatsApp is one more client of the Panta Mitra API, next to the web and mobile apps. It uses only the
official **Meta WhatsApp Business Cloud API**: no WhatsApp Web automation, QR-login libraries, browser
scraping or personal-account bots.

## How it works

```
Meta Cloud API ──POST /api/v1/whatsapp/webhook──▶ signature check (X-Hub-Signature-256)
                                                   store message once (unique wamid) ─▶ 200 OK at once
                                                   background: engine.handle(message)
                                                      │  one number at a time, in order
                                                      ▼
                                       app/whatsapp/engine.py   global words, linking, confirmations, step-up
                                       app/whatsapp/{farmer,buyer,transporter,fpo}.py   role menus and flows
                                                      │  in-process HTTP call, as the linked user
                                                      ▼
                                       the same FastAPI routes the apps use
                                       (/me, /uploads, /extract, /cases, /surplus, /loads, /fpo/*, …)
```

* **No duplicated business logic.** Every action is an ordinary API call made in-process with a short-lived
  access token for the linked user (`app/whatsapp/api.py`). Role checks, FPO scoping, validation, idempotency
  keys, rate limits, the ledger, DARE re-planning, notifications and the audit log apply exactly as in the apps.
* **Notifications.** `services/notify.py` now also sends every notification to a linked WhatsApp number
  (`app/whatsapp/outbound.py`): an interactive message inside the 24-hour customer-service window, a
  pre-approved template outside it, nothing after STOP. A new DARE plan reaches the farmer as
  "🎉 New buyer offer!" with **Accept / Reject / View Details**. Buyers who never linked WhatsApp keep getting
  the `new_load` template as before.
* **Durability.** Each inbound message is stored with its payload before processing; the job runner
  (`worker.py`) re-processes any message a restart interrupted. Messages older than 24 hours (Meta catching
  up after an outage) are logged and skipped, never acted on.
* **Delivery status.** `sent → delivered → read / failed` from Meta's status webhooks is kept on each
  outbound row (`wa_messages`, 90-day TTL). Statuses arriving out of order never move a message backwards.

## Identity and permissions

* A WhatsApp number is linked to an account only after proof of the phone: a 6-digit **SMS code** sent through
  the existing OTP endpoints (`/auth/otp/request|verify`; the app session it opens is closed at once), or a
  code from the signed-in app (`POST /api/v1/whatsapp/link-code`, then send `LINK 123456`). With
  `WHATSAPP_LINK_REQUIRES_SMS_OTP=false` the Meta-verified sender number alone links it.
* An existing user is recognised by their number and goes straight to their own menu after the code.
* **Choosing a role in the chat grants nothing.** "Farmer", "Buyer" and "Transporter" only start the same
  registration the apps use; farmers still need FPO membership approval, buyers FPO verification before
  offering, transporters FPO verification before trips. "FPO Member" only explains that the FPO administrator
  grants access in the dashboard (`/admin/users/{id}/fpo-role`).
* **FPO high-risk actions** (reject a listing, verify/suspend a buyer or transporter, record pickup weights,
  confirm a payment for a farmer, decide a dispute) need a confirmation **and** a fresh SMS security code
  (step-up, valid `WHATSAPP_STEP_UP_MINUTES`). Both are in the audit log.
* Every state change is confirmed with a one-time button nonce stored on the conversation; an old, replayed
  or forged button runs nothing.
* A farmer's minimum price is asked as private, shown only to the farmer and their FPO, and never appears in
  any buyer message. Buyers see village and district, never the farmer's name or phone, until a load is
  confirmed (the API's own rule).

## What each role can do

| Role | Menu |
|---|---|
| Farmer | Register (name, village, mandal, district, state, experience, crops, FPO, location with permission or FPO location as approximate, photo) · **Sell My Crops**: Telugu/English voice note → existing STT provider → rule-based extraction (never invents) → follow-up questions → photos (whole lot, close-up, replace) → review → **Confirm / Edit / Cancel** · My Crop Listings · Buyer Offers (full terms before accepting) · Pickup Status (truck, weighing, photos, confirm delivery, report short weight / damage / wrong grading / not delivered) · My Payments (money received, not received, receipt, earnings) · Profile · Help |
| Buyer | Register · Find Produce / Available Lots (by crop, distance, time left; photos; grade with its source: FPO-checked, farmer's estimate or AI estimate, never shown as verified unless the FPO checked it) · offers and counter-offers · My Orders (confirm, cancel, record delivery) · Make Payment (records a direct UPI/bank payment; Panta Mitra never holds money) · Delivery Tracking · receipts |
| Transporter | Register (FPO verifies) · My Assignments · Accept / reject · pickup and drop details · status updates with photos and an optional location · delivery proof · earnings and score |
| FPO staff | Farmer verification · pending listings (approve, ask a correction, reject) · crop quality (grade split, weighed kg) · DARE plans and re-plan · buyers · transporters and truck booking · weighing and dispatch · payments · disputes · reports and ledger check |

Words that work anywhere: **Menu / Hi**, **Language / భాష**, **Help**, **Cancel**, **STOP**, **START**.

## Setting it up (free tier)

1. Meta for Developers → create an app (type Business) → add **WhatsApp**. The test number and up to five
   test recipients are free; a real business number needs Meta business verification.
2. Render dashboard → API service → Environment (never in git):

   | Variable | Value |
   |---|---|
   | `WHATSAPP_PROVIDER` | `meta` (`mock` for local development: logs only, refused in production) |
   | `WHATSAPP_PHONE_NUMBER_ID` | from WhatsApp → API Setup |
   | `WHATSAPP_ACCESS_TOKEN` | a **System User** permanent token with `whatsapp_business_messaging` |
   | `WHATSAPP_APP_SECRET` | App settings → Basic → App secret (webhook signatures) |
   | `WHATSAPP_VERIFY_TOKEN` | any long random string |
   | `WHATSAPP_BUSINESS_NUMBER` | the number users message, e.g. `+9190000…` |
   | `WHATSAPP_REENGAGE_TEMPLATE` | optional: an approved Utility template with two body variables (title, body) |
   | `WHATSAPP_GRAPH_VERSION` | default `v26.0` |
   | `STT_PROVIDER` | `bhashini` or `whisper` for voice notes (see `.env.example`) |

3. WhatsApp → Configuration → Webhook: callback `https://<api>/api/v1/whatsapp/webhook`, verify token as
   above, subscribe to the **messages** field.
4. Optional: `WHATSAPP_AUDIO_CONVERT=wav` converts voice notes to 16 kHz mono WAV with ffmpeg when it is
   installed (OGG/Opus is accepted by both STT providers, so this is off by default).

Templates (WhatsApp Manager → Message templates) are needed only for messages sent more than 24 hours after
the user last wrote: `new_load` (buyers, existing) and the optional re-engagement template above.

## Limits and follow-ups

* One API instance processes a number's messages in order (an in-process lock). Running several API
  instances needs a shared lock (e.g. a MongoDB lease) first.
* A farmer asked by the FPO to correct a listing sees the reason and fields on WhatsApp but fixes it in the
  app for now.
* Buyer document upload (GSTIN/FSSAI certificates) and PDF receipts are app/dashboard only; WhatsApp shows a
  text receipt.
* Status lines inside detail messages are partly English; menus, questions and confirmations are bilingual.
* Meta's per-number messaging limits apply; a 429 or 5xx from Meta is retried once, then logged as failed.
