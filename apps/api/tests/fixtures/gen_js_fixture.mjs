// Regenerates js_engine_demo.json from the web app's JS engine:
//   node apps/api/tests/fixtures/gen_js_fixture.mjs > apps/api/tests/fixtures/js_engine_demo.json
import { buildRescuePlan, replanAfterCancel } from '../../../web/src/lib/engine.js'
import { INITIAL_BUYERS, DEFAULT_LOT, BASELINE_PRICE } from '../../../web/src/lib/data.js'
const strip = (p) => JSON.parse(JSON.stringify(p, (k, v) => (k === 'buyer' ? v.id : v)))
const p1 = buildRescuePlan(DEFAULT_LOT, INITIAL_BUYERS, BASELINE_PRICE)
const p2 = replanAfterCancel(DEFAULT_LOT, INITIAL_BUYERS, 'b3', BASELINE_PRICE).plan
// extra scenarios
const scen = []
for (const qty of [200, 500, 1000, 2500, 5000]) for (const h of [4, 12, 36, 72]) for (const split of [{A:50,B:30,C:20},{A:10,B:20,C:70},{A:100,B:0,C:0}]) for (const base of [3, 6]) {
  const lot = { ...DEFAULT_LOT, qtyKg: qty, hoursLeft: h, gradeSplit: split }
  scen.push({ lot, baseline: base, plan: strip(buildRescuePlan(lot, INITIAL_BUYERS, base)) })
}
console.log(JSON.stringify({ buyers: INITIAL_BUYERS, lot: DEFAULT_LOT, baseline: BASELINE_PRICE, initial: strip(p1), afterCancelB3: strip(p2), scenarios: scen }, null, 1))
