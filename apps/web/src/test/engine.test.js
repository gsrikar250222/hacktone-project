import { describe, expect, it } from 'vitest'
import { buildRescuePlan, replanAfterCancel } from '../lib/engine'
import { BASELINE_PRICE, DEFAULT_LOT, INITIAL_BUYERS } from '../lib/data'

describe('DARE engine (demo data)', () => {
  it('1000 kg tomato: ₹7,656 net vs ₹3,000 at the mandi', () => {
    const plan = buildRescuePlan(DEFAULT_LOT, INITIAL_BUYERS, BASELINE_PRICE)
    expect(plan.net).toBe(7656)
    expect(plan.baseline).toBe(3000)
    expect(plan.feasible).toBe(true)
  })

  it('re-plans to ₹7,440 when Namma HoReCa Supply cancels', () => {
    const namma = INITIAL_BUYERS.find((b) => b.name === 'Namma HoReCa Supply')
    const { plan } = replanAfterCancel(DEFAULT_LOT, INITIAL_BUYERS, namma.id, BASELINE_PRICE)
    expect(plan.net).toBe(7440)
    expect(plan.lines.some((l) => l.buyer.id === namma.id)).toBe(false)
  })

  it('says no plan is feasible instead of inventing buyers', () => {
    const plan = buildRescuePlan({ ...DEFAULT_LOT, hoursLeft: 0.5 }, INITIAL_BUYERS, BASELINE_PRICE)
    expect(plan.lines).toHaveLength(0)
    expect(plan.feasible).toBe(false)
  })
})
