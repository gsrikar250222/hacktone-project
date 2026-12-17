import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// Live-API mode with a fake server: every number on screen must come from these responses.
const responses = {}
let currentUser = null
vi.mock('../lib/api', () => ({
  API_URL: 'https://api.example.test',
  apiEnabled: true,
  api: vi.fn((path) => {
    const key = Object.keys(responses).find((k) => path.startsWith(k))
    return key ? Promise.resolve(responses[key]) : Promise.reject(Object.assign(new Error(`No mock for ${path}`), { status: 500 }))
  }),
  send: vi.fn(() => Promise.resolve({})),
  newKey: () => 'test-key-123456',
  auth: { token: () => 'x', logout: vi.fn(), setUser: vi.fn(), config: () => Promise.resolve(responses['/api/v1/auth/config']), google: vi.fn() },
  refresh: vi.fn(() => Promise.reject(new Error('no session'))),
  onAuthChange: () => () => {},
  fmtINR: (n) => '₹' + Math.round(n ?? 0).toLocaleString('en-IN'),
}))
vi.mock('../lib/auth', () => ({
  useAuth: () => ({ user: currentUser, ready: true, logout: vi.fn() }),
  isFpoRole: (u) => ['fpo_admin', 'fpo_staff', 'super_admin'].includes(u?.role),
  AuthProvider: ({ children }) => children,
}))

const { default: FarmerHome } = await import('../pages/FarmerHome')
const { default: BuyerHome } = await import('../pages/BuyerHome')
const { default: Landing } = await import('../pages/Landing')
const { Navbar } = await import('../components/ui')
const { default: Login } = await import('../pages/Login')

const at = (ui) => render(<MemoryRouter>{ui}</MemoryRouter>)
const geo = { type: 'Point', coordinates: [78.5, 13.55] }

beforeEach(() => { for (const k of Object.keys(responses)) delete responses[k] })

describe('farmer dashboard', () => {
  it('shows real money figures and honest empty states', async () => {
    currentUser = { id: 'u1', role: 'farmer', name: 'Ravi', phone: '+919800000001' }
    Object.assign(responses, {
      '/api/v1/me': { user: currentUser, onboardingComplete: true, farmer: { id: 'f1', village: 'Kalikiri', district: 'Annamayya', crops: ['Tomato'], membershipStatus: 'active', fpoId: 'x', location: geo } },
      '/api/v1/farm/profit': { actual: { receivedPaise: 1234500, stillOwedPaise: 0, settledNetPaise: 1500000, profitPaise: 900000, expensesPaise: 600000, soldKg: 800 }, estimate: { netPaise: 0, loads: 0 } },
      '/api/v1/cases': [],
      '/api/v1/prices': { items: [], lastUpdated: null },
      '/api/v1/farm/harvests': [],
      '/api/v1/notifications': [],
      '/api/v1/price-alerts': [],
    })
    at(<FarmerHome />)
    expect(await screen.findByText('₹12,345')).toBeInTheDocument()
    expect(screen.getByText(/Namaskaram, Ravi/)).toBeInTheDocument()
    expect(await screen.findByText(/No rescue cases yet/)).toBeInTheDocument()
    expect(screen.getByText(/Mandi prices have not been updated yet/)).toBeInTheDocument()
  })

  it('asks a new farmer to set up their account', async () => {
    currentUser = { id: 'u2', role: null, phone: '+919800000002' }
    responses['/api/v1/me'] = { user: currentUser, farmer: null, buyer: null, onboardingComplete: false }
    responses['/api/v1/fpos'] = []
    at(<FarmerHome />)
    expect(await screen.findByRole('heading', { name: /set up your farmer account/i })).toBeInTheDocument()
  })
})

describe('buyer dashboard', () => {
  it('lists loads to confirm and empty sections', async () => {
    currentUser = { id: 'u3', role: 'buyer', name: 'Asha', phone: '+919800000003' }
    Object.assign(responses, {
      '/api/v1/me': { user: currentUser, onboardingComplete: true, buyer: { id: 'b1', businessName: 'Asha Foods', city: 'Tirupati', acceptedCrops: ['Tomato'], acceptedGrades: ['A', 'B'], verified: true, type: 'retail', location: geo } },
      '/api/v1/loads': [{ id: 's1', caseNo: 'HR-2001', crop: 'Tomato', kg: 400, status: 'assigned', buyerConfirmed: false, village: 'Kalikiri' }],
      '/api/v1/surplus': [],
      '/api/v1/offers': [],
      '/api/v1/payments': [],
      '/api/v1/buyer/reliability': { score: null, band: 'new', loadsDelivered: 0, loadsCancelled: 0, windowDays: 90 },
    })
    at(<BuyerHome />)
    expect(await screen.findByRole('button', { name: /confirm load/i })).toBeInTheDocument()
    expect(screen.getByText('Asha Foods')).toBeInTheDocument()
    expect(await screen.findByText(/No stuck lots within 300 km/)).toBeInTheDocument()
  })
})

describe('payments through the platform', () => {
  it('offers Pay now for a settled payment and hides the manual claim', async () => {
    currentUser = { id: 'u4', role: 'buyer', name: 'Asha', phone: '+919800000003' }
    Object.assign(responses, {
      '/api/v1/me': { user: currentUser, onboardingComplete: true, buyer: { id: 'b1', businessName: 'Asha Foods', city: 'Tirupati', acceptedCrops: ['Tomato'], acceptedGrades: ['A'], verified: true, type: 'retail', location: geo } },
      '/api/v1/loads': [], '/api/v1/surplus': [], '/api/v1/offers': [],
      '/api/v1/payments': [{ id: 'p1', shipmentId: 's1', caseNo: 'HR-2002', amount: 4200, status: 'pending', method: null, reference: null, paidAt: null, createdAt: new Date().toISOString(), duePaise: 420000, payOnline: true }],
      '/api/v1/buyer/reliability': { score: null, band: 'new', loadsDelivered: 0, loadsCancelled: 0, windowDays: 90 },
    })
    at(<BuyerHome />)
    expect(await screen.findByRole('button', { name: /pay ₹4,200 now/i })).toBeInTheDocument()
    expect(screen.queryByText('I have paid')).not.toBeInTheDocument()
  })
})

describe('sign in', () => {
  it('signs in with Google; no phone-code form when the server has phone codes off', async () => {
    currentUser = null
    localStorage.setItem('hr_lang', 'en')
    responses['/api/v1/auth/config'] = { googleClientId: '123-abc.apps.googleusercontent.com', phoneOtp: false }
    at(<Login />)
    expect(await screen.findByTestId('google-signin')).toBeInTheDocument()
    expect(screen.queryByText(/Send code/)).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Mobile number/)).not.toBeInTheDocument()
  })

  it('says so when Google sign-in is not set up on the server', async () => {
    currentUser = null
    localStorage.setItem('hr_lang', 'en')
    responses['/api/v1/auth/config'] = { googleClientId: null, phoneOtp: false }
    at(<Login />)
    expect(await screen.findByText(/GOOGLE_CLIENT_ID/)).toBeInTheDocument()
  })
})

describe('no demo content', () => {
  it('landing and navbar have no demo labels or sample buyers', async () => {
    currentUser = null
    responses['/api/v1/public/impact'] = { casesRescued: 0, kgSaved: 0, rupeesRecovered: 0, extraOverMandi: 0, totalCases: 0 }
    at(<><Navbar /><Landing /></>)
    expect(await screen.findByText(/How a rescue works/i)).toBeInTheDocument()
    const text = document.body.textContent
    for (const bad of ['Live demo', 'demo data', 'Namma HoReCa', 'FreshMart', 'Sri Balaji', 'HR-1041', '7,656', 'Watch a live rescue']) {
      expect(text).not.toContain(bad)
    }
  })

  it('landing shows live counters when the platform has rescues', async () => {
    currentUser = null
    responses['/api/v1/public/impact'] = { casesRescued: 3, kgSaved: 2500, rupeesRecovered: 21000, extraOverMandi: 9000, totalCases: 5 }
    at(<Landing />)
    expect(await screen.findByText(/Live on Panta Mitra/)).toBeInTheDocument()
  })
})
