// SOS report draft shared by the three SOS steps (voice → details → photo).
import { createContext, useContext, useState, type ReactNode } from 'react'

export type Grade = { A: number; B: number; C: number }
export type SosDraft = {
  transcript: string
  voiceUri: string | null
  crop: string
  qtyKg: string
  reason: 'buyer_cancelled' | 'price_crash' | 'unsold' | 'truck_breakdown' | 'other'
  lat: number | null
  lng: number | null
  ripeness: 'green' | 'turning' | 'ripe' | 'overripe'
  shade: boolean
  photoUri: string | null
  grade: Grade
  voiceToken: string | null
  photoToken: string | null
  aiGrade: (Grade & { confidence: number; model: string; notes?: string | null }) | null
}
const initial: SosDraft = {
  transcript: '', voiceUri: null, crop: 'Tomato', qtyKg: '', reason: 'buyer_cancelled', lat: null, lng: null,
  ripeness: 'ripe', shade: true, photoUri: null, grade: { A: 50, B: 30, C: 20 }, voiceToken: null, photoToken: null, aiGrade: null,
}
const Ctx = createContext<{ draft: SosDraft; set: (p: Partial<SosDraft>) => void; reset: () => void }>({ draft: initial, set: () => {}, reset: () => {} })

export function SosProvider({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState(initial)
  return <Ctx.Provider value={{ draft, set: (p) => setDraft((d) => ({ ...d, ...p })), reset: () => setDraft(initial) }}>{children}</Ctx.Provider>
}
export const useSos = () => useContext(Ctx)

export const CROPS = [
  { id: 'Tomato', emoji: '🍅', te: 'టమాటా' }, { id: 'Onion', emoji: '🧅', te: 'ఉల్లిపాయ' }, { id: 'Mango', emoji: '🥭', te: 'మామిడి' },
  { id: 'Banana', emoji: '🍌', te: 'అరటి' }, { id: 'Chilli', emoji: '🌶️', te: 'మిరప' },
]

/** Same rule as the API/engine (spoilage_hours): shown as a countdown before the case is sent. */
export function spoilageHours(ripeness: SosDraft['ripeness'], shade: boolean, tempC = 32) {
  const base = { green: 168, turning: 96, ripe: 48, overripe: 18 }[ripeness]
  return Math.round(base * (tempC > 30 ? 0.75 : 1) * (shade ? 1 : 0.7))
}
