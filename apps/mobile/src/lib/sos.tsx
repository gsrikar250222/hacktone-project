// SOS report draft shared by the three SOS steps (voice → details → photo).
import { createContext, useContext, useState, type ReactNode } from 'react'

export type Grade = { A: number; B: number; C: number }
export type PhotoKind = 'full_lot' | 'close_up' | 'damage' | 'packaging' | 'scale' | 'other'
export type DraftPhoto = { uri: string; kind: PhotoKind; token: string | null; status: 'sending' | 'sent' | 'failed'; grade?: SosDraft['aiGrade'] }
export type VoiceField = { value: string | number; evidence: string }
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
  grade: Grade
  voiceToken: string | null
  aiGrade: (Grade & { confidence: number; model: string; notes?: string | null }) | null
  // listing details (all optional) and where each value came from
  variety: string
  harvestDate: string | null
  readyFrom: string | null
  packaging: 'crates' | 'bags' | 'loose' | 'other' | null
  expectedPrice: string
  minPrice: string
  notes: string
  photos: DraftPhoto[]
  noCamera: boolean
  voiceFields: Record<string, VoiceField>
}
const initial: SosDraft = {
  transcript: '', voiceUri: null, crop: 'Tomato', qtyKg: '', reason: 'buyer_cancelled', lat: null, lng: null,
  ripeness: 'ripe', shade: true, grade: { A: 50, B: 30, C: 20 }, voiceToken: null, aiGrade: null,
  variety: '', harvestDate: null, readyFrom: null, packaging: null, expectedPrice: '', minPrice: '', notes: '',
  photos: [], noCamera: false, voiceFields: {},
}
type SetDraft = (p: Partial<SosDraft> | ((d: SosDraft) => Partial<SosDraft>)) => void
const Ctx = createContext<{ draft: SosDraft; set: SetDraft; reset: () => void }>({ draft: initial, set: () => {}, reset: () => {} })

export function SosProvider({ children }: { children: ReactNode }) {
  const [draft, setDraft] = useState(initial)
  const set: SetDraft = (p) => setDraft((d) => ({ ...d, ...(typeof p === 'function' ? p(d) : p) }))
  return <Ctx.Provider value={{ draft, set, reset: () => setDraft(initial) }}>{children}</Ctx.Provider>
}

/** Apply extracted voice fields to the draft. A value the farmer already typed or picked is never overwritten. */
export function applyVoice(d: SosDraft, fields: Record<string, VoiceField>): Partial<SosDraft> {
  const p: Partial<SosDraft> = {}
  const used: Record<string, VoiceField> = {}
  const take = (k: string, apply: () => void, empty: boolean) => { if (fields[k] && empty) { apply(); used[k] = fields[k] } }
  take('crop', () => { p.crop = String(fields.crop.value) }, !d.voiceFields.crop && d.crop === initial.crop)
  take('qtyKg', () => { p.qtyKg = String(fields.qtyKg.value) }, !d.qtyKg)
  take('reason', () => { p.reason = fields.reason.value as SosDraft['reason'] }, !d.voiceFields.reason && d.reason === initial.reason)
  take('variety', () => { p.variety = String(fields.variety.value) }, !d.variety)
  take('harvestDate', () => { p.harvestDate = String(fields.harvestDate.value) }, !d.harvestDate)
  take('readyFrom', () => { p.readyFrom = String(fields.readyFrom.value) }, !d.readyFrom)
  take('packaging', () => { p.packaging = fields.packaging.value as SosDraft['packaging'] }, !d.packaging)
  take('expectedPricePerKg', () => { p.expectedPrice = String(fields.expectedPricePerKg.value) }, !d.expectedPrice)
  take('minPricePerKg', () => { p.minPrice = String(fields.minPricePerKg.value) }, !d.minPrice)
  p.voiceFields = { ...d.voiceFields, ...used }
  return p
}
export const useSos = () => useContext(Ctx)

export const CROPS = [
  { id: 'Tomato', emoji: '🍅', te: 'టమాటా' }, { id: 'Onion', emoji: '🧅', te: 'ఉల్లిపాయ' }, { id: 'Mango', emoji: '🥭', te: 'మామిడి' },
  { id: 'Banana', emoji: '🍌', te: 'అరటి' }, { id: 'Chilli', emoji: '🌶️', te: 'మిరప' }, { id: 'Brinjal', emoji: '🍆', te: 'వంకాయ' },
]

/** Same rule as the API/engine (spoilage_hours): shown as a countdown before the case is sent. */
export function spoilageHours(ripeness: SosDraft['ripeness'], shade: boolean, tempC = 32) {
  const base = { green: 168, turning: 96, ripe: 48, overripe: 18 }[ripeness]
  return Math.round(base * (tempC > 30 ? 0.75 : 1) * (shade ? 1 : 0.7))
}
