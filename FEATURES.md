# Panta Mitra (పంట మిత్ర): every feature

Panta Mitra helps farmers whose sale has failed. When a buyer cancels, prices crash or the truck doesn't come, it finds new buyers and trucks within hours, working with the farmer's FPO. It does the money maths for the farmer and tracks every rupee until the farmer is paid.

**The apps**
- Website (Hostinger), with a farmer dashboard, a buyer dashboard, an FPO command centre, a DARE admin console and a transporter portal.
- Mobile app (Expo), for farmers and buyers.
- API (FastAPI and MongoDB, on Render).

**Languages:** Telugu and English throughout.

Features are marked:
- ✅ works now;
- 🔑 built, but needs a provider key to turn on;
- 🆕 new in this release.

---

## 1. Sign-in and accounts
- ✅ **Google sign-in** on the website. The API checks each Google token against Google's signing keys, the audience, the issuer, the expiry and that the email is verified.
- ✅ **Phone OTP sign-in** for the mobile app and local development. It can be switched off with `AUTH_PHONE_OTP_ENABLED=false`. It is rate-limited per number and per IP, and codes are hashed.
- ✅ **Role selection** after first sign-in (Farmer, Buyer or Transporter), then onboarding:
  - Farmers give their village, district, crops, land, FPO, UPI ID and mobile number.
  - Buyers give business details, GSTIN, the crops and grades they buy, and their receiving hours.
- ✅ **Admins:** DARE admins are set by email (`SUPER_ADMIN_EMAILS`) or by phone. FPO admin and staff roles are granted in the admin console.
- ✅ **Sessions:** short-lived access tokens. Refresh tokens rotate, and reuse of an old one is detected.
- ✅ **Language:** Telugu or English, remembered per device and per user.

## 2. Farmer
- ✅ **"My sale failed" SOS:** report crop, quantity, reason and hours before spoilage, with an optional A/B/C quality split.
- ✅ **Photos of the lot**, on the web and the app. 🔑 AI grading from photos needs `GRADING_PROVIDER=anthropic`.
- ✅ **Voice note in Telugu**, on the web and the app. 🔑 Speech-to-text needs Whisper or Bhashini.
- ✅ **Rescue plan.** The DARE engine (CP-SAT optimiser) splits the lot across buyers to get the most money after transport and handling.
  - It shows "You earn ₹X" next to the mandi-only price.
  - It explains why each buyer was picked or rejected.
  - "What if?" tries changes without booking anything.
- ✅ **Accepting a plan** books the buyers. If a buyer cancels, re-planning is automatic and the farmer sees the new plan within seconds.
- ✅ **Money:** money received, money still owed, sales after transport and commission, and profit after the farmer's own costs.
- ✅ **Farm expense book**, which works offline and syncs later.
- ✅ **Harvest calendar**, with a suggested harvest day.
- ✅ **Mandi prices:** AGMARKNET (data.gov.in) prices with 7-day history for nearby markets.
- ✅ **Payments:** confirm "money received" or report "not received" (a payment dispute goes to the FPO).
- ✅ **Notifications** in the app. 🔑 WhatsApp delivery needs Meta keys.
- ✅ **Lot history and QR code:** a public lot page that shows no people, prices or places.
- 🆕 ✅ **Weather at your farm:** a 4-day forecast for the farmer's own location.
  - It warns about rain ("pick and cover, sell picked crates first") and heat ("tomatoes soften fast, sell within a day or two").
  - Data comes from Open-Meteo (free, no key, CC BY 4.0).
- 🆕 ✅ **Best price to sell:** the best mandi price right now and whether prices went up or down this week.
- 🆕 ✅ **Price alerts:** "tell me when Tomato reaches ₹20/kg", for any mandi or one mandi.
  - Checked automatically whenever new prices arrive.
  - One alert per new price day, never repeated.
  - Up to 10 alerts per user.
- 🆕 ✅ **Share a lot on WhatsApp:** one tap sends crop, quantity, place, urgency and the lot's public link to buyers the farmer knows.
- 🆕 ✅ **Listen:** reads the plan aloud in Telugu or English using the phone's own voice, for farmers who prefer listening to reading.
- 🆕 ✅ **Install as an app:** the website installs on a phone's home screen (web app manifest, Panta Mitra icon).
- 🆕 ✅ **Price trend forecast:** on the "Best price" card, a straight-line fit of the last days' mandi prices predicts the next 3 days, shown only when the fit is good (R² ≥ 0.5). It says "waiting may pay" or "selling sooner is safer".
- 🆕 ✅ **Farm tools** (`/#/tools`, Telugu and English). Six calculators that run on the phone with no API and no internet after the page loads:
  - **Water:** how much to irrigate today. Reference evapotranspiration (Hargreaves–Samani, FAO-56 radiation formula) × crop coefficient, minus effective rain, divided by drip/sprinkler/flood efficiency. Gives mm, litres for the farm size and pump hours.
  - **Heat clock:** growing degree days (GDD) above the crop's base temperature, so the farmer sees how many days until harvest at today's temperatures.
  - **Shelf life:** a Q10 temperature model. Every 10 °C warmer roughly halves to thirds the shelf life, so it shows days left at the current temperature and how much is lost to spoilage while waiting.
  - **Which market pays most:** for up to three mandis, net money after round-trip truck cost (the right truck is picked by load), handling, and spoilage on the road. Shows the winner and by how much.
  - **Fertilizer:** from N-P-K need per acre (crop defaults included), how many bags of urea, DAP and MOP to buy and the cost.
  - **Money:** break-even price per kg and break-even yield from the farmer's costs, plus profit at today's price.

## 3. Buyer
- ✅ **Loads:** confirm or cancel (with a reason). Delivery is recorded as received kg and grade, and a shortfall or rejection opens a dispute.
- ✅ **Surplus lots nearby:** stuck lots within 300 km, sorted by urgency. Buyers can make an offer on a lot or post their daily capacity.
- ✅ **Negotiation:** counter-offers and replies.
- ✅ **Cart checkout** across several lots (mobile app).
- ✅ **Reliability score:** strong, fair, weak or new, from the last 90 days of loads.
- 🆕 ✅ **Pay online through Panta Mitra (Cashfree):** UPI, card or net banking.
  - Cashfree webhooks are accepted only with a valid signature.
  - Amounts are checked against what is owed.
  - If a webhook is lost, the payment is checked again when the buyer returns from Cashfree.
  - The farmer and the FPO see the payment at once.
- ✅ **Manual "I have paid":** used only when online payment is not configured.
- ✅ **Payment receipts.**
- 🆕 ✅ **Install as an app.**

## 4. FPO command centre
- ✅ **Overview:** every case, buyer and shipment, and the money recovered.
- ✅ **Triage:** check reported lots in staff-assisted mode.
- ✅ **Buyers:** verify buyers, see their reliability, and confirm a buyer by phone.
- ✅ **Farmers:** approve membership and see each farmer's performance.
- ✅ **Operations:** book trucks, weigh at pickup with photo proof, track shipments, and collect transport quotes.
- ✅ **Disputes:** delivery and payment disputes, with decisions.
- ✅ **Money and finance:** a double-entry ledger in paise with reconciliation and reversals. Exports to CSV.
- ✅ **Payments on a farmer's behalf:** confirm receipt with evidence.
- ✅ **Harvest calendar** for all members.
- ✅ **Performance:** farmers, buyers and transporters.
- ✅ **Anomaly alerts:** unusual prices, weights or payments.
- ✅ **What-if analysis.**
- ✅ **Settings:** costs, commission, baseline market and triage mode.
- ✅ **Reports.**

## 5. Transporter
- ✅ Registration, with verification by the FPO.
- ✅ Availability, trip requests and quotes.
- ✅ Accept or reject trips.
- ✅ Trip events with photos.
- ✅ Earnings and a transporter score.

## 6. DARE admin console
- ✅ Overview, FPOs (create and list) and users (suspend, set FPO role).
- ✅ Disputes, alerts and the audit log.
- ✅ Broadcast messages.
- ✅ Manual price sync.

## 7. Platform and trust
- ✅ **Honest by design:** no fake buyers or prices. If nothing works, it says "No feasible plan".
- ✅ **Public pages:** landing, how it works, for FPOs, live impact counters (real data only), map explorer, about, contact, privacy and terms.
- ✅ **WhatsApp channel** (code complete; 🔑 needs Meta Cloud API keys).
  - Register by chat.
  - Voice listing.
  - Re-engagement templates.
  - A step-up SMS code for risky FPO actions.
- ✅ **Mandi price sync:** nightly from data.gov.in. An office-PC sync script covers hosts that data.gov.in blocks.
- ✅ **Security:**
  - Role checks on every endpoint.
  - Idempotency keys on writes.
  - Per-user write rate limits.
  - Audit log.
  - Signed upload tokens.
  - Signed file URLs.
  - Security headers.
  - Secrets only in environment variables.
- ✅ **Reliability:**
  - Background jobs: lapse unconfirmed buyers, expire offers, auto-acknowledge deliveries, outbox, price alerts.
  - A keep-awake ping for the free hosting plan.
  - Sentry support.
  - JSON logs.
- ✅ **Tests and CI:**
  - API: 479 tests.
  - Web: 32 tests (including checks of the maths against the FAO-56 worked example).
  - Mobile: unit tests and a type check.
  - Seven end-to-end browser flows (farmer, buyer, FPO, admin, transporter, insights, mobile cart), run in GitHub Actions on every PR.

## 8. Needs a key or an account (built, switched off until configured)
| Feature | What to set |
| --- | --- |
| AI photo grading | `GRADING_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` |
| Telugu speech-to-text | `STT_PROVIDER=whisper` or `bhashini` plus its key |
| WhatsApp messages and channel | `WHATSAPP_PROVIDER=meta` plus the Meta app keys (docs/whatsapp.md) |
| SMS (only if phone sign-in is turned back on) | `SMS_PROVIDER=msg91` or `twilio` plus keys |
| Live payments | Cashfree live keys, `CASHFREE_ENV=production` |
| Paying farmers out automatically | Cashfree Easy Split or Payouts, with farmer KYC (not built yet) |
| Google sign-in in the mobile app | not built yet (the mobile app uses phone OTP) |

## 9. External APIs: how many we need

**Short answer: 6 are required to run the product. Everything else is optional.** Every required one is already wired; you only set keys.

### Required (6)
| # | Service | What it does | Cost | Wired? | What to set |
| --- | --- | --- | --- | --- | --- |
| 1 | MongoDB Atlas | Database | Free M0 tier | ✅ | `MONGODB_URI` |
| 2 | Render | Runs the API | Free plan (sleeps when idle; paid plan removes that) | ✅ | render.production.yaml |
| 3 | Hostinger | Hosts the website | Your plan | ✅ | `VITE_API_URL` at build |
| 4 | Google Identity Services | Google sign-in | Free | ✅ | `GOOGLE_CLIENT_ID` |
| 5 | Cashfree Payment Gateway | Buyers pay online | Free to integrate, fee per transaction | ✅ | `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_ENV` |
| 6 | data.gov.in (AGMARKNET) | Mandi prices | Free key | ✅ (nightly + office-PC sync) | `DATA_GOV_API_KEY` |

### Optional, free, no key needed
| Service | What it does | Note |
| --- | --- | --- |
| Open-Meteo | Weather card | Free for non-commercial use. A commercial launch needs their paid plan (or self-host, it is open source). |
| OpenFreeMap | Map tiles | Free, no key. |
| Expo push | Mobile notifications | Free, no key. |
| OSRM / OpenRouteService | Road distances | Default is straight-line (haversine) × road factor, no API at all. OSRM demo is fair-use; ORS needs a free key. |

### Optional, need a key (some paid)
| Service | What it does | Cost |
| --- | --- | --- |
| Anthropic (Claude) | AI grading from lot photos | Paid per use |
| Whisper (OpenAI) or Bhashini | Telugu speech-to-text | Whisper paid; Bhashini free after registration |
| Meta WhatsApp Cloud API | WhatsApp alerts and chat channel | Per-conversation charges |
| MSG91 or Twilio | SMS codes | Paid, only if phone OTP sign-in is turned back on |
| S3 / Cloudflare R2 | Photo storage | Default is MongoDB GridFS, so not needed |
| Sentry | Error tracking | Free tier |

Scripts loaded by the website: Google Fonts, the Google sign-in script and the Cashfree checkout script.

### Built in-house: maths and physics, no API at all
These run in our own code, so they cost nothing and work even when every outside service is down:
- **Rescue optimiser** (Google OR-Tools CP-SAT, runs inside our API): splits a lot across buyers for the most money.
- **Irrigation** (evapotranspiration, FAO-56 / Hargreaves–Samani).
- **Growing degree days** harvest clock.
- **Shelf life and spoilage** (Q10 temperature model).
- **Transport and cold-chain loss:** truck choice by load, round-trip cost, spoilage on the road.
- **Fertilizer dosing** (N-P-K to bags of urea, DAP, MOP).
- **Break-even** price and yield.
- **Price forecast** (least-squares trend line with an R² quality check).
- **Distances** (haversine great-circle formula).

Open-source data and libraries used:
- Open-Meteo (CC BY 4.0) for weather.
- OpenStreetMap / OSRM for road distances.
- AGMARKNET via data.gov.in (Government Open Data Licence – India) for mandi prices.
- Google OR-Tools (Apache-2.0) for the optimiser.
- React, Vite, Tailwind CSS, framer-motion and lucide (MIT/ISC) for the website.
- FastAPI and Beanie (MIT) for the API.
