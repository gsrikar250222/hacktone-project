import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { FinanceView, FlagCard, HarvestView, PerformanceView, WhatIfResults } from '../pages/FpoInsights'
import { perKg, rupees } from '../lib/money'

const at = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>)

describe('money formatting', () => {
  it('formats integer paise and never invents a value', () => {
    expect(rupees(1234567)).toBe('₹12,346')
    expect(rupees(null)).toBe('—')
    expect(perKg(1250)).toBe('₹12.50/kg')
    expect(perKg(undefined)).toBe('—')
  })
})

const finance = {
  actual: { label: 'Actual: settled sales and confirmed receipts in the ledger', salesGrossPaise: 1000000, farmerNetPaise: 800000, transportPaise: 200000,
    commissionPaise: 0, receivedPaise: 500000, transportPaidPaise: 0, kgSold: 1000, avgPricePerKgPaise: 1000, farmerExtraVsMandiPaise: 300000, mandiValuePaise: 500000, settledLoads: 2 },
  receivables: { outstandingPaise: 500000, aging: { not_due: { count: 0, amountPaise: 0 }, '1_7': { count: 0, amountPaise: 0 }, '8_30': { count: 1, amountPaise: 500000 }, over_30: { count: 0, amountPaise: 0 } },
    overdue: [{ paymentId: 'p1', buyerId: 'b1', buyerName: 'Sri Lakshmi Traders', amountPaise: 500000, daysOverdue: 10, status: 'pending' }] },
  estimate: { label: 'Estimate: accepted loads not settled yet (plan values, not money)', netPaise: 90000, kg: 300, loads: 1 },
  byCrop: [{ crop: 'Tomato', grossPaise: 1000000, farmerNetPaise: 800000, kg: 1000 }], byBuyer: [], monthly: [],
  reconciliation: { ok: true, journals: 4, paymentMismatches: 0 },
}

describe('FPO finance', () => {
  it('keeps actual money and estimates apart', () => {
    at(<FinanceView d={finance} />)
    expect(screen.getAllByText('₹10,000').length).toBeGreaterThan(0)
    expect(screen.getByText('Sales (settled)')).toBeInTheDocument()
    expect(screen.getByText(/Estimate: accepted loads not settled yet/)).toBeInTheDocument()
    expect(screen.getByText(/Sri Lakshmi Traders · 10 days/)).toBeInTheDocument()
    expect(screen.getByText(/No settled sales in this period/)).toBeInTheDocument()
    expect(screen.getByText(/Ledger reconciles/)).toBeInTheDocument()
  })
})

describe('what-if', () => {
  it('shows today, each scenario, the change and why', () => {
    at(<WhatIfResults data={{ disclaimer: 'Simulation only. Prices are not forecast.', solver: 'cpsat', baselinePricePerKg: 6, offersConsidered: 3, bestScenarioId: null,
      current: { soldKg: 1000, mandiKg: 0, netPaise: 900000 },
      scenarios: [{ id: 's1', label: 'Wait 12 hours', why: ['Hotel Annapurna no longer takes produce (Offer expires before 12 h from now)'], notes: [],
        result: { soldKg: 600, mandiKg: 400, netPaise: 700000 }, deltaNetPaise: -200000, verdict: 'worse' }] }} />)
    expect(screen.getByText(/Prices are not forecast/)).toBeInTheDocument()
    expect(screen.getByText('Wait 12 hours')).toBeInTheDocument()
    expect(screen.getByText('−₹2,000')).toBeInTheDocument()
    expect(screen.getByText(/no longer takes produce/)).toBeInTheDocument()
  })
})

describe('alerts', () => {
  const flag = { id: 'f1', severity: 'high', score: 80, title: 'Offer far above other buyers', subjectLabel: 'Bait Traders', active: true, status: 'open',
    explanation: 'A price far above the market can be bait.', evidence: { price: 95, medianPeer: 10 } }
  it('needs a note before a decision and hides review from staff', () => {
    const { rerender } = at(<FlagCard f={flag} canReview />)
    const confirm = screen.getByRole('button', { name: 'Confirm concern' })
    expect(confirm).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Review note'), { target: { value: 'called the buyer' } })
    expect(confirm).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: /Show evidence/ }))
    expect(screen.getByText(/"medianPeer": 10/)).toBeInTheDocument()
    rerender(<MemoryRouter><FlagCard f={flag} canReview={false} /></MemoryRouter>)
    expect(screen.queryByRole('button', { name: 'Confirm concern' })).not.toBeInTheDocument()
  })
})

describe('performance and harvests', () => {
  it('shows no score when there is no data, with the disclaimer', () => {
    at(<PerformanceView d={{ disclaimer: 'Guidance only. Never used to penalise anyone.', totals: { farmers: 1, lotsReported: 0, lotsRescued: 0, settledNetPaise: 0, medianScore: null, needSupport: 0 },
      farmers: [{ farmerId: 'x', name: 'Ramesh', village: 'Madanapalle', membershipStatus: 'approved', lots: { reported: 0, rescued: 0 }, earnings: { settledNetPaise: 0, extraVsMandiPaise: 0 },
        listing: { avgGapPct: null }, responsiveness: { avgHoursToAccept: null }, score: { score: null, parts: [] } }] }} />)
    expect(screen.getByText(/Never used to penalise/)).toBeInTheDocument()
    expect(screen.getByText('no data')).toBeInTheDocument()
  })
  it('harvest calendar has an empty state and a day grid', () => {
    const { unmount } = at(<HarvestView d={{ crops: [], basis: '' }} />)
    expect(screen.getByText(/No member has planned a harvest/)).toBeInTheDocument()
    unmount()
    at(<HarvestView d={{ basis: 'Planned kg are estimates.', crops: [{ crop: 'Tomato', plannedKg: 3000, peakDay: '2026-12-20', days: [{ date: '2026-12-20', plannedKg: 3000, knownDemandKg: 500 }] }] }} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText(/busiest 2026-12-20/)).toBeInTheDocument()
  })
})
