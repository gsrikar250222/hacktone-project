# Harvest Rescue — mobile app (apps/mobile)

Expo SDK 58 · React Native · TypeScript · Expo Router · Reanimated. One app, two roles: Farmer and Buyer
(buyer screens arrive in Phase 5). English + Telugu, large touch targets, reduced-motion aware.

## Run
```bash
cd apps/mobile
npm install
EXPO_PUBLIC_API_URL=http://<your-computer-ip>:8000 npx expo start   # scan the QR code with a dev build
npx tsc --noEmit                                                     # typecheck
npx expo export --platform web                                       # web build (used for smoke tests)
```
The app talks to `apps/api`. Types come from `packages/shared` (generated from the API's OpenAPI schema).
Native modules used (audio, camera, location, secure store, notifications) need a development build:
`npx eas-cli@latest build --profile development`.

## Farmer flow
Language → phone → OTP → role → onboarding (GPS village, crops, FPO, masked UPI) → Home (SOS button,
active case, today's prices, tips) → SOS 1 voice (record, editable transcript) → SOS 2 crop/qty/location/reason
→ SOS 3 photo, grade split, spoilage countdown → radar search → plan (net vs mandi, buyer lines, why, rejected)
or "No feasible recovery plan" with the best real option → accept → deliveries, ETA and payment status.
Tabs: Home, Cases, Prices (7-day trends), Profile (UPI, language, help).

## Offline-first
* SOS reports made without signal are queued on the phone and sent automatically when the network returns
  (`src/lib/offline.ts`), then planned.
* Cases, case details, prices and the profile are cached and shown with an "Offline" note.
* Refresh token in the device keychain/keystore (`expo-secure-store`); access token only in memory.

## Builds
`eas.json` has development, staging and production profiles. You need an Expo account
(`npx eas-cli@latest login`) and, for stores, Google Play / Apple developer accounts.
