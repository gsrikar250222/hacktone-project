import { describe, expect, it } from 'vitest'
import {
  breakEven, compareMarkets, dayOfYear, doseForCrop, et0Hargreaves, extraterrestrialRadiation, fertilizerPlan,
  harvestByHeat, irrigationPlan, marketNet, pickVehicle, priceForecast, shelfLifeDays, spoilageFraction,
} from '../lib/agromath'

describe('FAO-56 sun and water', () => {
  it('matches FAO-56 Example 8 for extraterrestrial radiation (20°S, 3 Sept → 32.2 MJ/m²/day)', () => {
    expect(dayOfYear('2026-09-03')).toBe(246)
    expect(extraterrestrialRadiation(-20, 246)).toBeCloseTo(32.2, 1)
  })
  it('gives a plausible ET0 for Chittoor in December and scales with heat', () => {
    const cool = et0Hargreaves(29, 17, 13.2, 351)
    expect(cool).toBeGreaterThan(3)
    expect(cool).toBeLessThan(5.5)
    expect(et0Hargreaves(38, 24, 13.2, 120)).toBeGreaterThan(cool)
  })
  it('turns crop water need into litres and pump hours; rain reduces it', () => {
    const dry = irrigationPlan({ crop: 'Tomato', stage: 'mid', tmax: 32, tmin: 20, latDeg: 13.5, doy: 60, acres: 1, method: 'drip', pumpLph: 10000 })
    expect(dry.kc).toBe(1.15)
    expect(dry.etc).toBeCloseTo(dry.et0 * 1.15, 1)
    expect(dry.litres).toBeCloseTo(dry.grossMm * 4046.86, -2)
    expect(dry.pumpHours).toBeCloseTo(dry.litres / 10000, 1)
    const wet = irrigationPlan({ crop: 'Tomato', stage: 'mid', tmax: 32, tmin: 20, latDeg: 13.5, doy: 60, rainMm: 20 })
    expect(wet.netMm).toBe(0)
    const flood = irrigationPlan({ crop: 'Tomato', stage: 'mid', tmax: 32, tmin: 20, latDeg: 13.5, doy: 60, method: 'flood' })
    expect(flood.litres).toBeGreaterThan(dry.litres)
  })
})

describe('heat units', () => {
  it('counts days to harvest from growing degree days', () => {
    const r = harvestByHeat({ crop: 'Tomato', gddSoFar: 1000, tmax: 30, tmin: 20 }) // 15 °C·days a day, 250 left
    expect(r).toEqual({ perDay: 15, remaining: 250, days: 17 })
    expect(harvestByHeat({ crop: 'Tomato', gddSoFar: 1300, tmax: 30, tmin: 20 }).days).toBe(0)
  })
})

describe('shelf life (Q10)', () => {
  it('halves shelf life for every 10 °C warmer when Q10 is 2, and spoilage grows with time', () => {
    expect(shelfLifeDays('Brinjal', 20)).toBeCloseTo(5)
    expect(shelfLifeDays('Brinjal', 30)).toBeCloseTo(2.5)
    expect(shelfLifeDays('Tomato', 10)).toBeCloseTo(17.5)
    expect(spoilageFraction('Brinjal', 30, 30)).toBeCloseTo(0.5)
    expect(spoilageFraction('Brinjal', 30, 1000)).toBe(1)
  })
})

describe('which market', () => {
  it('picks a vehicle by load and nets price minus spoilage and round-trip transport', () => {
    expect(pickVehicle(700).capKg).toBe(750)
    expect(pickVehicle(2000).capKg).toBe(2500)
    const r = marketNet({ kg: 1000, pricePerKg: 10, km: 35, crop: 'Tomato', tempC: 20, speedKmh: 35, loadHours: 2 })
    // 3 h of 7 days → 1.79% + 2% handling; Bolero 2 × 35 km × ₹24; handling ₹0.5/kg
    expect(r.hours).toBe(3)
    expect(r.transport).toBe(1680)
    expect(r.net).toBe(Math.round(1000 * (1 - (3 / 168 + 0.02)) * 10 - 1680 - 500))
  })
  it('says when the farther, better-paying mandi is worth the trip', () => {
    const c = compareMarkets({ kg: 2000, crop: 'Tomato', tempC: 30 }, { pricePerKg: 8, km: 10 }, { pricePerKg: 14, km: 150 })
    expect(c.better).toBe('far')
    expect(c.gain).toBeGreaterThan(0)
    const d = compareMarkets({ kg: 300, crop: 'Tomato', tempC: 35 }, { pricePerKg: 10, km: 5 }, { pricePerKg: 11, km: 250 })
    expect(d.better).toBe('near')
  })
})

describe('fertilizer bags', () => {
  it('covers P with DAP, the rest of N with urea and K with MOP', () => {
    const f = fertilizerPlan({ n: 50, p: 25, k: 25, acres: 1 })
    expect(f.dap.kg).toBe(54) // 25 / 0.46
    expect(f.urea.kg).toBe(87) // (50 − 54.35 × 0.18) / 0.46
    expect(f.mop.kg).toBe(42) // 25 / 0.6
    expect(f.urea.buyBags).toBe(2) // 45 kg bags
    expect(f.total).toBe(f.dap.cost + f.urea.cost + f.mop.cost)
    expect(doseForCrop('Tomato')).toEqual({ n: 48.6, p: 24.3, k: 24.3 })
  })
})

describe('money', () => {
  it('break-even price and yield', () => {
    expect(breakEven({ cost: 60000, yieldKg: 10000, pricePerKg: 8 })).toEqual({ bePrice: 6, profit: 20000, beYield: 7500, safetyPct: 25 })
  })
  it('forecasts a rising price with a straight line and refuses with too little data', () => {
    const items = [1, 2, 3, 4, 5].map((d) => ({ date: `2026-12-0${d}`, modalPrice: 1000 + d * 100 }))
    const f = priceForecast(items, 3)
    expect(f.slopePerDay).toBe(1)
    expect(f.r2).toBe(1)
    expect(f.next).toEqual([16, 17, 18])
    expect(priceForecast(items.slice(0, 3))).toBeNull()
  })
})
