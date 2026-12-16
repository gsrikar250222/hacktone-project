# DARE – Digital Agriculture Rescue Ecosystem: product spec and build status

**Vision.** An agricultural surplus rescue platform that connects farmers, buyers, FPOs and transporters,
reduces food waste and raises farmer income.

**Pilot.** One FPO, tomatoes, Madanapalle cluster, staff-assisted operations. Expand crop by crop and FPO by FPO.

Status key: ✅ built and tested · 🟡 partly built (gap noted) · ⬜ not built yet.
"Where" names the surface: **M** = mobile app (farmer and buyer portals), **W** = web (FPO admin portal), **API** = shared services.

## Part 1: 11 high-impact features

| # | Feature | Status | Where | Notes |
|---|---|---|---|---|
| 1 | Voice-based surplus listing (Telugu/English) | 🟡 | M, API | Voice notes are recorded and stored, and the farmer can edit the text. Automatic transcription needs a speech-to-text provider key (`STT_PROVIDER`); the free deploy runs without one. |
| 2 | One-click crop upload (photos, kg, location, pickup) | ✅ | M | Photos, quantity, GPS/village location, hours left. Offline queue. |
| 3 | Smart expiry countdown | ✅ | M, W | Spoilage deadline per lot, urgent alerts, lots expire automatically. |
| 4 | Mandi price comparison | ✅ | M, API | Stored AGMARKNET modal prices vs DARE plan per kg. |
| 5 | QR-based lot tracking | ✅ | W, M, API | QR per lot; public scan page shows crop, kg, grade, status and dated milestones, never people, prices or places. Signed-in parties see the full timeline. |
| 6 | Digital weight proof | ✅ | M, W, API | Pickup weight per grade by FPO staff with scale/crate photos uploaded at the weigh step (only photos uploaded for that load are accepted), buyer's received kg, delivery photos. Buyers see the pickup photos on the load. |
| 7 | Live shipment status | ✅ | M, W | assigned → confirmed → booked → picked up → delivered → acknowledged, with realtime push. No GPS tracking of the truck. |
| 8 | Farmer payment tracker + receipts | ✅ | M, W | Pending / claimed / paid / disputed, overdue flags, receipts once the farmer or FPO confirms the money arrived. DARE never holds money. "Partial" is shown as received vs due. |
| 9 | Buyer reliability score | ✅ | M, W, API | Kept commitments, on-time payments, dispute-free deliveries over 180 days; "new" below 3 loads. Shown to buyers and FPOs; does not change the planner by itself. |
| 10 | One-tap dispute reporting | 🟡 | M, W | Short weight, grade, damaged, not delivered, with FPO decision. Delayed payment is reported via "not received yet", not a separate dispute type. |
| 11 | Food waste impact counter | ✅ | W, API | Kg rescued, farmer earnings vs mandi, public impact page. |

## Part 2: five portals

### 1. Farmer portal (mobile) 🟡
✅ OTP registration, FPO membership request and approval · ✅ Telugu/English · ✅ voice + photo listing · ✅ my lots ·
✅ mandi comparison · ✅ plans with buyer offers (accept a plan) · ✅ pickup and delivery status · ✅ weight proof ·
✅ payment tracking and receipts · ✅ dispute reporting · ✅ earnings per lot · ✅ lot history.
🟡 Negotiation: the farmer (API) or FPO staff (web, case page) asks a buyer on the plan for a higher price; mobile farmer screen not built yet · ⬜ farmer-side impact statistics screen.

### 2. Buyer portal (mobile) 🟡
✅ Registration with GSTIN/FSSAI, per-FPO verification · ✅ browse surplus near a location · ✅ post daily capacity
(standing procurement offers) · ✅ offer on a specific lot · ✅ confirm/cancel loads · ✅ receive and check quality ·
✅ payments and receipts · ✅ reliability profile.
✅ Search filters (quantity range, minimum share of a grade, sort by distance, urgency or size) · ✅ answer a counter-offer (accept re-plans the lot; decline keeps the price) · ⬜ delivery-time scheduling by the buyer · ⬜ GST invoices.

### 3. FPO admin portal (web) 🟡
✅ Farmer membership approval · ✅ triage (verify kg, grade, deadline) · ✅ buyer verification with reliability ·
✅ offers and plans · ✅ transport quotes and truck booking · ✅ pickup weighing and delivery monitoring ·
✅ dispute decisions · ✅ payment confirmation and ledger reconciliation · ✅ analytics and CSV reports · ✅ lot QR.
⬜ FPO self-registration (FPOs are created by an administrator) · ⬜ farmer performance reports.

### 4. Transporter portal (web, phone-friendly) 🟡
✅ Registration with an FPO and vehicle details · ✅ FPO admin verifies or suspends · ✅ loads needing a truck
(villages, buyer city, kg, deadlines; no farmer names or phones) · ✅ quotations that feed the FPO's transport quotes
and the planner · ✅ accept or reject a booked trip (rejecting alerts the FPO) · ✅ trip updates in order
(at pickup → left → at buyer → handed over) with photos · ✅ earnings from the FPO ledger · ✅ performance score.
FPO staff still weigh at pickup and the buyer still confirms receipt, so a transporter cannot change quantities or money.
⬜ Editing vehicles after registration · ⬜ live GPS tracking.

### 5. Super admin portal (web, /admin) 🟡
✅ Platform overview and system health (database, ledger reconciliation across all FPOs, failed and stuck jobs,
last price sync) · ✅ FPO registration and per-FPO health · ✅ account search, suspend/reactivate with a reason
(signs the person out everywhere) · ✅ assign FPO admin/staff roles · ✅ disputes past their deadline (escalations) ·
✅ alerts for review (token reuse, repeated buyer cancellations, payments mostly confirmed by staff instead of
farmers, repeated short-weight claims, failed jobs, transporters waiting) · ✅ in-app announcements by role and FPO ·
✅ audit log viewer.
⬜ National analytics beyond the overview counts · ⬜ editing FPO details after registration.
Platform fees and subscriptions are deliberately out of scope until there is a legal and commercial basis for them.
Alerts never block or penalise anyone automatically; a person decides.

## Part 3: shared services
✅ OTP auth, refresh rotation, role-based access, per-user write limits · ✅ farmers and FPOs · ✅ surplus listing ·
✅ CP-SAT planner with independent validator · ✅ orders and allocations with transactions · ✅ shipments ·
✅ double-entry ledger and reconciliation · ✅ SMS/WhatsApp/push notifications · ✅ disputes · ✅ analytics ·
✅ append-only audit log, phone masking in logs, restore drill.

## Part 4: roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Farmer and buyer portals, core marketplace | 🟡 core done, negotiation and filters built; farmer-side counter screen on mobile left |
| 2 | FPO admin and transporter portals | ✅ both built (small gaps listed above) |
| 3 | Super admin and all 11 features | 🟡 super admin console built; 8 of 11 features complete, 3 partial |
| 4 | AI, demand prediction, national expansion | ⬜ after a measured pilot |


## Farmer portal: voice + photo (P0)

Design and decisions: the "DARE farmer portal: voice + photo review and design" doc.

✅ Speak-to-fill registration (name, village, mandal, district, FPO) and listing (crop, kg, reason, variety,
harvest and pickup dates, packaging, prices). Rule-based extractor for English and Telugu (script or romanised):
it fills only values whose words are in the transcript, records those words, and lists what is still missing,
which the phone reads aloud (expo-speech). Typing always works.
✅ Listing review screen; the API refuses a listing without the farmer's confirmation.
✅ Up to 6 tagged photos per listing (whole lot required unless the farmer has no camera), each uploaded and
retried on its own; only lot photos are AI-graded, and the grade stays "AI suggestion" until FPO triage.
✅ Private minimum price: a floor in the planner, never shown to buyers or transporters.
✅ FPO decision: approve (weigh and grade), ask the farmer to correct named details, or reject, with a reason the
farmer reads; the farmer can change only the named details, confirms and resends.
✅ Buyers see a lot's exact pickup point only after confirming a load on it.
⬜ P1: farmer profile photo with consent, LLM extraction provider, draft saved across app restarts.
⬜ P2: map-pin picker on the phone, STT provider evaluation on real Telugu recordings.
⚠️ Extraction quality on real farmer speech is untested: it depends on the speech-to-text provider (none is
configured by default) and has only been tested on written sample sentences.

## Rescue map (web `/map`)

✅ Pick a place on the map (or use GPS) → DARE lists stuck lots, member farmers by village, buyers with open
capacity and available trucks within a radius, then ranks lot → buyer matches by estimated farmer earnings,
urgency or trip length, with the nearest free truck. Map tiles: OpenFreeMap (OpenStreetMap data, no API key).
Privacy: farmers appear only as village counts and only to their FPO; lot pins are rounded to about 1 km outside
the lot's FPO; buyers don't see competitors; transporters don't see prices; matches use only buyers the lot's FPO
verified. Matches are estimates; the planner still makes the plan and the farmer approves it.
⬜ Mobile map screen (needs a custom Expo build for MapLibre).
