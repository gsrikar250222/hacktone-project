import { describe, expect, it } from 'vitest'
import { bestMarket, lotShareText, weatherAdvice } from '../lib/insights'

describe('weather advice', () => {
  const base = { time: ['2026-12-18', '2026-12-19', '2026-12-20', '2026-12-21'], temperature_2m_max: [30, 31, 29, 30], temperature_2m_min: [20, 21, 19, 20] }
  it('warns about rain in the next two days', () => {
    const r = weatherAdvice({ ...base, precipitation_probability_max: [10, 70, 0, 0], precipitation_sum: [0, 8, 0, 0] })
    expect(r.kind).toBe('rain')
    expect(r.days).toHaveLength(4)
  })
  it('warns about heat, else says the days are good', () => {
    expect(weatherAdvice({ ...base, temperature_2m_max: [37, 30, 30, 30], precipitation_probability_max: [0, 0, 0, 0] }).kind).toBe('hot')
    expect(weatherAdvice({ ...base, precipitation_probability_max: [0, 10, 80, 0] }).kind).toBe('good') // rain only on day 3
  })
})

describe('best market', () => {
  it('picks the highest latest price and the week trend there', () => {
    const items = [
      { market: 'Madanapalle', district: 'A', date: '2026-12-10', modalPrice: 1000 },
      { market: 'Madanapalle', district: 'A', date: '2026-12-16', modalPrice: 1500 },
      { market: 'Kolar', district: 'K', date: '2026-12-16', modalPrice: 1200 },
    ]
    expect(bestMarket(items)).toMatchObject({ market: 'Madanapalle', perKg: 15, change: 50 })
    expect(bestMarket([])).toBeNull()
  })
})

describe('share text', () => {
  it('has crop, quantity, place, urgency and the link, nothing private', () => {
    const now = Date.parse('2026-12-17T00:00:00Z')
    const t = lotShareText({ crop: 'Tomato', qtyKg: 1200, place: 'Kalikiri', spoilageDeadline: '2026-12-18T12:00:00Z', url: 'https://x/#/lot/HR-1?t=abc' }, now)
    expect(t).toContain('Tomato 1,200 kg ready near Kalikiri')
    expect(t).toContain('within 36 hours')
    expect(t).toContain('https://x/#/lot/HR-1?t=abc')
  })
})

describe('farm tools page', async () => {
  const { render, screen } = await import('@testing-library/react')
  const { MemoryRouter } = await import('react-router-dom')
  const { LangProvider } = await import('../lib/lang')
  const { default: Tools } = await import('../pages/Tools')
  it('shows all six calculators with answers from the default values', () => {
    render(<MemoryRouter><LangProvider><Tools /></LangProvider></MemoryRouter>)
    for (const h of ['How much water today', 'When will it be ready', 'How long will it keep', 'Which mandi pays more after transport', 'Fertilizer: how many bags', 'Break-even and profit']) {
      expect(screen.getByText(h)).toBeInTheDocument()
    }
    expect(screen.getByText(/You break even at/)).toHaveTextContent('₹6/kg')
    expect(screen.getByText(/leaves you/)).toBeInTheDocument()
    expect(screen.getByText(/DAP:/)).toBeInTheDocument()
  })
})

describe('ErrorBox', async () => {
  const { render, screen } = await import('@testing-library/react')
  const { ErrorBox } = await import('../pages/Fpo')
  it('shows the message of an Error object instead of crashing', () => {
    render(<ErrorBox error={new Error('Server is waking up')} />)
    expect(screen.getByRole('alert').textContent).toContain('Server is waking up')
  })
})
