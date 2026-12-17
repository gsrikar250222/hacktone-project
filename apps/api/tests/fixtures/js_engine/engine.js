// Reference copy of the browser DARE engine (removed from the web app). Used only to check the Python port; not shipped.
// ─────────────────────────────────────────────────────────────
//  DARE — Dynamic Agricultural Recovery Engine (frontend version)
//
//  Given a stuck lot of produce and a list of buyers, it builds the
//  plan that earns the farmer the most money AFTER transport and
//  handling costs, while respecting:
//    • buyer capacity          • grades each buyer accepts
//    • spoilage deadline       • buyer status (cancelled buyers are skipped)
//
//  Method: score every (grade → buyer) pair by net ₹/kg, then fill the
//  best pairs first (greedy). For a hackathon demo this is fast and
//  explainable. In the backend, swap this for an OR-Tools MILP solver
//  (same inputs/outputs) when you add per-trip vehicle costs.
// ─────────────────────────────────────────────────────────────

export const COSTS = {
  handlingPerKg: 0.5,     // ₹/kg loading, crates, sorting
  transportBase: 0.4,     // ₹/kg fixed part
  transportPerKm: 0.012,  // ₹/kg per km
  avgSpeedKmh: 35,        // truck speed on AP roads
}

const R = 6371
export function distanceKm(a, b) {
  const toRad = (d) => (d * Math.PI) / 180
  const dLat = toRad(b.lat - a.lat)
  const dLng = toRad(b.lng - a.lng)
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2
  // ×1.3 road factor: roads are longer than straight lines
  return Math.round(2 * R * Math.asin(Math.sqrt(h)) * 1.3)
}

export function transportPerKg(km) {
  return +(COSTS.transportBase + COSTS.transportPerKm * km).toFixed(2)
}

/** Split total kg into grades using the AI grading result (A/B/C %). */
export function gradeQuantities(qtyKg, gradeSplit) {
  const A = Math.round((qtyKg * gradeSplit.A) / 100)
  const B = Math.round((qtyKg * gradeSplit.B) / 100)
  return { A, B, C: qtyKg - A - B }
}

/**
 * @param lot    { crop, qtyKg, gradeSplit:{A,B,C}, location:{lat,lng}, hoursLeft }
 * @param buyers [{ id, name, type, location, prices:{A?,B?,C?}, capacityKg, receiveHours, status }]
 * @param baselinePrice ₹/kg the farmer gets by dumping everything at the local mandi
 */
export function buildRescuePlan(lot, buyers, baselinePrice = 3) {
  const supply = gradeQuantities(lot.qtyKg, lot.gradeSplit)
  const capacity = {}
  const rejected = []
  const pairs = []

  for (const b of buyers) {
    const km = distanceKm(lot.location, b.location)
    const travelH = +(km / COSTS.avgSpeedKmh + b.receiveHours).toFixed(1)

    if (b.status === 'cancelled') { rejected.push({ buyer: b, reason: 'Cancelled by buyer' }); continue }
    if (travelH > lot.hoursLeft) { rejected.push({ buyer: b, reason: `Needs ${travelH}h — only ${lot.hoursLeft}h before spoilage` }); continue }

    capacity[b.id] = b.capacityKg
    const tpk = transportPerKg(km)
    for (const g of ['A', 'B', 'C']) {
      const price = b.prices[g]
      if (price == null) continue
      const net = +(price - tpk - COSTS.handlingPerKg).toFixed(2)
      if (net <= baselinePrice - 0.01 && b.type !== 'mandi') continue // not worth it vs local mandi
      pairs.push({ buyer: b, grade: g, price, km, travelH, transportPerKg: tpk, netPerKg: net })
    }
  }

  // Best net ₹/kg first; prefer faster buyers on ties (fresher = safer)
  pairs.sort((x, y) => y.netPerKg - x.netPerKg || x.travelH - y.travelH)

  const left = { ...supply }
  const linesByBuyer = new Map()
  for (const p of pairs) {
    const take = Math.min(left[p.grade], capacity[p.buyer.id])
    if (take <= 0) continue
    left[p.grade] -= take
    capacity[p.buyer.id] -= take
    const key = p.buyer.id
    if (!linesByBuyer.has(key)) linesByBuyer.set(key, { buyer: p.buyer, km: p.km, travelH: p.travelH, items: [] })
    linesByBuyer.get(key).items.push({
      grade: p.grade, kg: take, price: p.price,
      gross: take * p.price,
      transport: Math.round(take * p.transportPerKg),
      handling: Math.round(take * COSTS.handlingPerKg),
    })
  }

  const lines = [...linesByBuyer.values()].map((l) => {
    const kg = l.items.reduce((s, i) => s + i.kg, 0)
    const gross = l.items.reduce((s, i) => s + i.gross, 0)
    const costs = l.items.reduce((s, i) => s + i.transport + i.handling, 0)
    return { ...l, kg, gross: Math.round(gross), costs, net: Math.round(gross - costs) }
  }).sort((a, b) => b.net - a.net)

  const unallocated = left.A + left.B + left.C
  const gross = lines.reduce((s, l) => s + l.gross, 0)
  const costs = lines.reduce((s, l) => s + l.costs, 0)
  const net = gross - costs
  const baseline = Math.round(lot.qtyKg * baselinePrice)

  return {
    feasible: lines.length > 0,
    supply, lines, rejected, unallocated,
    gross, costs, net, baseline,
    extra: net - baseline,
    upliftPct: baseline ? Math.round(((net - baseline) / baseline) * 100) : 0,
  }
}

/** Re-run the plan after a buyer cancels. Returns the new plan + what changed. */
export function replanAfterCancel(lot, buyers, cancelledId, baselinePrice) {
  const updated = buyers.map((b) => (b.id === cancelledId ? { ...b, status: 'cancelled' } : b))
  return { buyers: updated, plan: buildRescuePlan(lot, updated, baselinePrice) }
}

/** Simple spoilage estimate for tomatoes (hours), by ripeness and storage. */
export function spoilageHours({ ripeness = 'ripe', shade = true, tempC = 32 }) {
  const base = { green: 168, turning: 96, ripe: 48, overripe: 18 }[ripeness] ?? 48
  const heat = tempC > 30 ? 0.75 : 1
  return Math.round(base * heat * (shade ? 1 : 0.7))
}
