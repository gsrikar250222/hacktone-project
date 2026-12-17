// Exports the sample data (apps/api/tests/fixtures/js_engine/data.js) to JSON for the Python seed script,
// so local and test databases use the same numbers as the engine parity tests.
//   node apps/api/scripts/export_demo_data.mjs > apps/api/app/seed_data/demo.json
import { INITIAL_BUYERS, INITIAL_CASES, MANDI_PRICES, BASELINE_PRICE, DEFAULT_LOT, PLACES } from '../tests/fixtures/js_engine/data.js'
console.log(JSON.stringify({ buyers: INITIAL_BUYERS, cases: INITIAL_CASES, mandiPrices: MANDI_PRICES, baselinePrice: BASELINE_PRICE, defaultLot: DEFAULT_LOT, places: PLACES }, null, 1))
