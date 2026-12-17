/* Farm maths and physics, computed in the browser: no external API, no key. Every function is pure and
 * unit-tested (src/test/agromath.test.js). Results are estimates for planning, labelled as such in the UI.
 *
 * Sources for the constants:
 *  - FAO Irrigation and Drainage Paper 56 (Allen et al., 1998): extraterrestrial radiation (eq. 21-25),
 *    Hargreaves ET0 (eq. 52), single crop coefficients Kc (Table 12).
 *  - Growing degree days: the standard average method, GDD = max(0, (Tmax + Tmin)/2 − Tbase).
 *  - Shelf life: the Q10 temperature rule used in post-harvest science, L(T) = Lref · Q10^((Tref − T)/10).
 *  - Fertilizer grades: Urea 46-0-0, DAP 18-46-0, MOP 0-0-60 (Fertiliser Control Order, India).
 */

export const ACRE_M2 = 4046.86
export const HA_PER_ACRE = 0.404686

// ── Crops ─────────────────────────────────────────────────────────────────
// kc: FAO-56 Table 12 (initial, mid-season, late). tbase °C and gddToHarvest (°C·days from transplanting)
// are typical values from extension literature. shelf: days at refT °C for ripe produce, with its Q10.
// npk: a common recommended dose in kg/ha (N, P2O5, K2O); farmers should prefer their soil-test advice.
export const CROPS = {
  Tomato: { kc: [0.6, 1.15, 0.8], tbase: 10, gddToHarvest: 1250, shelf: { days: 7, refT: 20, q10: 2.5 }, npk: [120, 60, 60] },
  Onion: { kc: [0.7, 1.05, 0.75], tbase: 6, gddToHarvest: 1600, shelf: { days: 60, refT: 25, q10: 2.0 }, npk: [100, 50, 50] },
  Chilli: { kc: [0.6, 1.05, 0.9], tbase: 10, gddToHarvest: 1400, shelf: { days: 7, refT: 20, q10: 2.2 }, npk: [120, 60, 60] },
  Brinjal: { kc: [0.6, 1.05, 0.9], tbase: 10, gddToHarvest: 1300, shelf: { days: 5, refT: 20, q10: 2.0 }, npk: [100, 50, 50] },
  Banana: { kc: [0.5, 1.1, 1.0], tbase: 14, gddToHarvest: 3000, shelf: { days: 4, refT: 20, q10: 2.5 }, npk: [200, 60, 300] },
  Mango: { kc: [0.6, 0.9, 0.75], tbase: 12, gddToHarvest: 1800, shelf: { days: 5, refT: 25, q10: 2.5 }, npk: [100, 50, 100] },
}
export const CROP_NAMES = Object.keys(CROPS)

const round = (x, d = 1) => Math.round(x * 10 ** d) / 10 ** d

// ── Sun and water (FAO-56) ────────────────────────────────────────────────
export function dayOfYear(date = new Date()) {
  const d = new Date(date)
  const start = Date.UTC(d.getUTCFullYear(), 0, 0)
  return Math.floor((Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - start) / 86400000)
}

/** Extraterrestrial radiation Ra (MJ m⁻² day⁻¹) for a latitude (°) and day of year: FAO-56 eq. 21. */
export function extraterrestrialRadiation(latDeg, doy) {
  const phi = (latDeg * Math.PI) / 180
  const dr = 1 + 0.033 * Math.cos((2 * Math.PI * doy) / 365)
  const delta = 0.409 * Math.sin((2 * Math.PI * doy) / 365 - 1.39)
  const ws = Math.acos(Math.min(Math.max(-Math.tan(phi) * Math.tan(delta), -1), 1))
  return ((24 * 60) / Math.PI) * 0.082 * dr * (ws * Math.sin(phi) * Math.sin(delta) + Math.cos(phi) * Math.cos(delta) * Math.sin(ws))
}

/** Reference evapotranspiration ET0 (mm/day) by Hargreaves (FAO-56 eq. 52): needs only temperatures. */
export function et0Hargreaves(tmax, tmin, latDeg, doy) {
  const ra = extraterrestrialRadiation(latDeg, doy) * 0.408 // MJ → mm of water evaporated
  const tmean = (tmax + tmin) / 2
  return Math.max(0, 0.0023 * ra * (tmean + 17.8) * Math.sqrt(Math.max(tmax - tmin, 0)))
}

export const STAGES = ['initial', 'mid', 'late']
export const EFFICIENCY = { drip: 0.9, sprinkler: 0.75, flood: 0.6 }

/** Water a crop needs today and how long to run the pump. Effective rain = 80% of rain (FAO rule of thumb). */
export function irrigationPlan({ crop = 'Tomato', stage = 'mid', tmax, tmin, latDeg, doy, rainMm = 0, acres = 1,
  method = 'drip', pumpLph = 0 }) {
  const c = CROPS[crop] || CROPS.Tomato
  const kc = c.kc[Math.max(STAGES.indexOf(stage), 0)]
  const et0 = et0Hargreaves(tmax, tmin, latDeg, doy)
  const etc = et0 * kc
  const netMm = Math.max(etc - 0.8 * rainMm, 0)
  const eff = EFFICIENCY[method] || 0.75
  const grossMm = netMm / eff
  const litres = grossMm * ACRE_M2 * acres // 1 mm on 1 m² = 1 litre
  return {
    et0: round(et0, 2), kc, etc: round(etc, 2), netMm: round(netMm, 2), grossMm: round(grossMm, 2),
    litres: Math.round(litres), pumpHours: pumpLph > 0 ? round(litres / pumpLph, 1) : null,
  }
}

// ── Heat units ────────────────────────────────────────────────────────────
export function gddDay(tmax, tmin, tbase) {
  return Math.max(0, (tmax + tmin) / 2 - tbase)
}

/** Days left to harvest from heat accumulated so far and the typical daily temperatures ahead. */
export function harvestByHeat({ crop = 'Tomato', gddSoFar = 0, tmax, tmin, target }) {
  const c = CROPS[crop] || CROPS.Tomato
  const need = (target ?? c.gddToHarvest) - gddSoFar
  const perDay = gddDay(tmax, tmin, c.tbase)
  if (need <= 0) return { perDay: round(perDay), remaining: 0, days: 0 }
  return { perDay: round(perDay), remaining: Math.round(need), days: perDay > 0 ? Math.ceil(need / perDay) : null }
}

// ── Shelf life and spoilage (Q10 rule) ────────────────────────────────────
export function shelfLifeDays(crop, tempC) {
  const s = (CROPS[crop] || CROPS.Tomato).shelf
  return s.days * s.q10 ** ((s.refT - tempC) / 10)
}

/** Share of the lot no longer saleable after `hours` at `tempC` (linear quality loss over the shelf life). */
export function spoilageFraction(crop, tempC, hours) {
  return Math.min(Math.max(hours / (shelfLifeDays(crop, tempC) * 24), 0), 1)
}

// ── Which market? Transport physics + money ───────────────────────────────
export const VEHICLES = [
  { name: 'Tata Ace (750 kg)', capKg: 750, perKm: 18 },
  { name: 'Bolero pickup (1.5 t)', capKg: 1500, perKm: 24 },
  { name: 'Eicher 407 (2.5 t)', capKg: 2500, perKm: 32 },
  { name: '10-wheeler (9 t)', capKg: 9000, perKm: 55 },
]

export function pickVehicle(kg) {
  return VEHICLES.find((v) => v.capKg >= kg) || VEHICLES[VEHICLES.length - 1]
}

/** Net money from selling `kg` at a market `km` away: price after in-transit spoilage, minus a round-trip
 * truck (trucks needed = ceil(kg / capacity)), minus handling. Time on the road = km / speed + loading. */
export function marketNet({ kg, pricePerKg, km, crop = 'Tomato', tempC = 30, speedKmh = 35, loadHours = 2,
  handlingPerKg = 0.5, perKm }) {
  const v = pickVehicle(kg)
  const trucks = Math.max(1, Math.ceil(kg / v.capKg))
  const hours = km / speedKmh + loadHours
  const lost = spoilageFraction(crop, tempC, hours) + 0.02 // + 2% handling damage
  const soldKg = kg * (1 - Math.min(lost, 1))
  const transport = 2 * km * (perKm ?? v.perKm) * trucks
  const net = soldKg * pricePerKg - transport - kg * handlingPerKg
  return { vehicle: v.name, trucks, hours: round(hours), lostPct: round(Math.min(lost, 1) * 100), soldKg: Math.round(soldKg),
    transport: Math.round(transport), net: Math.round(net) }
}

export function compareMarkets(common, near, far) {
  const a = marketNet({ ...common, ...near })
  const b = marketNet({ ...common, ...far })
  return { near: a, far: b, better: b.net > a.net ? 'far' : 'near', gain: Math.abs(b.net - a.net) }
}

// ── Fertilizer: nutrients → bags ──────────────────────────────────────────
export const FERT = {
  urea: { n: 0.46, bagKg: 45, price: 266.5 },
  dap: { n: 0.18, p: 0.46, bagKg: 50, price: 1350 },
  mop: { k: 0.6, bagKg: 50, price: 1700 },
}

/** kg/acre of N, P2O5, K2O → kg and bags of DAP (all the P), Urea (N left after DAP) and MOP (all the K). */
export function fertilizerPlan({ n, p, k, acres = 1, prices = {} }) {
  const dapKg = (p / FERT.dap.p) * acres
  const ureaKg = (Math.max(n - (p / FERT.dap.p) * FERT.dap.n, 0) / FERT.urea.n) * acres
  const mopKg = (k / FERT.mop.k) * acres
  const line = (key, kg) => {
    const f = FERT[key]
    const bags = kg / f.bagKg
    return { kg: Math.round(kg), bags: round(bags, 1), buyBags: Math.ceil(bags - 1e-9), cost: Math.round(Math.ceil(bags - 1e-9) * (prices[key] ?? f.price)) }
  }
  const out = { dap: line('dap', dapKg), urea: line('urea', ureaKg), mop: line('mop', mopKg) }
  out.total = out.dap.cost + out.urea.cost + out.mop.cost
  return out
}

/** A crop's recommended dose converted from kg/ha to kg/acre. */
export function doseForCrop(crop) {
  const [n, p, k] = (CROPS[crop] || CROPS.Tomato).npk
  return { n: round(n * HA_PER_ACRE), p: round(p * HA_PER_ACRE), k: round(k * HA_PER_ACRE) }
}

// ── Money ─────────────────────────────────────────────────────────────────
export function breakEven({ cost, yieldKg, pricePerKg }) {
  const bePrice = yieldKg > 0 ? cost / yieldKg : null
  const profit = yieldKg * pricePerKg - cost
  const beYield = pricePerKg > 0 ? cost / pricePerKg : null
  return { bePrice: bePrice == null ? null : round(bePrice, 2), profit: Math.round(profit),
    beYield: beYield == null ? null : Math.round(beYield),
    safetyPct: pricePerKg > 0 && bePrice != null ? round(((pricePerKg - bePrice) / pricePerKg) * 100) : null }
}

/** Least-squares line through daily average prices (₹/kg) → the next `ahead` days, with R² as a confidence
 * signal. Needs 4 or more distinct days. Prices in the API are ₹/quintal. */
export function priceForecast(items, ahead = 3) {
  const byDay = new Map()
  for (const r of items || []) {
    const d = String(r.date).slice(0, 10)
    const v = byDay.get(d) || []
    v.push(r.modalPrice / 100)
    byDay.set(d, v)
  }
  const days = [...byDay.keys()].sort()
  if (days.length < 4) return null
  const t0 = Date.parse(days[0])
  const xs = days.map((d) => (Date.parse(d) - t0) / 86400000)
  const ys = days.map((d) => byDay.get(d).reduce((s, x) => s + x, 0) / byDay.get(d).length)
  const n = xs.length
  const mx = xs.reduce((s, x) => s + x, 0) / n
  const my = ys.reduce((s, y) => s + y, 0) / n
  let sxy = 0, sxx = 0, syy = 0
  for (let i = 0; i < n; i++) { sxy += (xs[i] - mx) * (ys[i] - my); sxx += (xs[i] - mx) ** 2; syy += (ys[i] - my) ** 2 }
  const slope = sxx ? sxy / sxx : 0
  const intercept = my - slope * mx
  const r2 = syy ? (sxy * sxy) / (sxx * syy) : 1
  const last = xs[n - 1]
  const next = Array.from({ length: ahead }, (_, i) => round(Math.max(intercept + slope * (last + i + 1), 0), 2))
  return { slopePerDay: round(slope, 2), r2: round(r2, 2), next, lastAvg: round(ys[n - 1], 2) }
}
