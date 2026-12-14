import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import { BASELINE_PRICE, DEFAULT_LOT, INITIAL_BUYERS, INITIAL_CASES } from './data'
import { STRINGS } from './i18n'
import { buildRescuePlan } from './engine'

// One shared store so the Farmer app, Buyer app and FPO dashboard
// all react to the same events (e.g. a buyer cancels → farmer gets a new plan).
// In production this becomes your FastAPI backend + websockets / Firebase.
const Ctx = createContext(null)

export function StoreProvider({ children }) {
  const [lang, setLang] = useState('en')
  const [buyers, setBuyers] = useState(INITIAL_BUYERS)
  const [cases, setCases] = useState(INITIAL_CASES)
  const [lot, setLot] = useState(DEFAULT_LOT)
  const [accepted, setAccepted] = useState(false)
  const [events, setEvents] = useState([]) // live feed for notifications
  const [planVersion, setPlanVersion] = useState(1)

  const plan = useMemo(() => buildRescuePlan(lot, buyers, BASELINE_PRICE), [lot, buyers])

  const push = useCallback((e) => {
    setEvents((xs) => [{ id: Math.random().toString(36).slice(2), at: Date.now(), ...e }, ...xs].slice(0, 30))
  }, [])

  const cancelBuyer = useCallback((id) => {
    const b = buyers.find((x) => x.id === id)
    setBuyers((xs) => xs.map((x) => (x.id === id ? { ...x, status: 'cancelled' } : x)))
    setPlanVersion((v) => v + 1)
    push({ kind: 'cancel', title: `${b?.name ?? 'Buyer'} cancelled`, body: 'DARE re-planned the rescue automatically.' })
  }, [buyers, push])

  const addOffer = useCallback((offer) => {
    const id = 'b' + Date.now()
    setBuyers((xs) => [...xs, { id, status: 'confirmed', rating: 4.5, receiveHours: 2, ...offer }])
    setPlanVersion((v) => v + 1)
    push({ kind: 'offer', title: `New buyer: ${offer.name}`, body: `${offer.capacityKg} kg capacity posted` })
  }, [push])

  const acceptPlan = useCallback(() => {
    setAccepted(true)
    setCases((cs) => cs.map((c) => (c.id === 'HR-1041' ? { ...c, status: 'In transit', recovered: plan.net } : c)))
    push({ kind: 'accept', title: 'Ramesh accepted the plan', body: `${plan.lines.length} buyers · net ₹${plan.net.toLocaleString('en-IN')}` })
  }, [plan, push])

  const resetDemo = useCallback(() => {
    setBuyers(INITIAL_BUYERS); setCases(INITIAL_CASES); setLot(DEFAULT_LOT)
    setAccepted(false); setEvents([]); setPlanVersion(1)
  }, [])

  const value = {
    lang, setLang, t: STRINGS[lang],
    buyers, cases, lot, setLot, plan, planVersion,
    accepted, events,
    cancelBuyer, addOffer, acceptPlan, resetDemo, push,
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useStore = () => useContext(Ctx)
