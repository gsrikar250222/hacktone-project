// Exports the web app's demo data (apps/web/src/lib/data.js) to JSON for the Python seed script,
// so the seeded database and the /demo page always use the same numbers.
//   node apps/api/scripts/export_demo_data.mjs > apps/api/app/seed_data/demo.json
import { INITIAL_BUYERS, INITIAL_CASES, MANDI_PRICES, BASELINE_PRICE, DEFAULT_LOT, PLACES } from '../../web/src/lib/data.js'
console.log(JSON.stringify({ buyers: INITIAL_BUYERS, cases: INITIAL_CASES, mandiPrices: MANDI_PRICES, baselinePrice: BASELINE_PRICE, defaultLot: DEFAULT_LOT, places: PLACES }, null, 1))
