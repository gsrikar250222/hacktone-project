import { useEffect, useState } from 'react'
import { LocateFixed } from 'lucide-react'
import { api, auth, send } from '../lib/api'
import { BUYER_TYPES } from '../lib/labels'
import { Btn, Field, Page, Panel, SignOut, field } from '../components/portal'
import { ErrorState } from '../components/states'

/* First-time setup on the web for farmers and buyers (same API as the mobile app). */

// Town centres used when the browser cannot share a location. The farmer can refine it later in the app.
const TOWNS = {
  Madanapalle: [13.55, 78.5], Chittoor: [13.22, 79.1], Tirupati: [13.63, 79.42], Anantapur: [14.68, 77.6],
  Kurnool: [15.83, 78.04], Kadapa: [14.47, 78.82], Nellore: [14.44, 79.99], Guntur: [16.3, 80.44],
  Vijayawada: [16.51, 80.65], Visakhapatnam: [17.69, 83.22], Hyderabad: [17.39, 78.49], Bengaluru: [12.97, 77.59],
  Kolar: [13.14, 78.13], Chennai: [13.08, 80.27],
}
const CROPS = ['Tomato', 'Onion', 'Chilli', 'Mango', 'Banana', 'Brinjal', 'Potato', 'Okra']

function useLocation(initialTown) {
  const [town, setTown] = useState(initialTown)
  const [gps, setGps] = useState(null)
  const [msg, setMsg] = useState('')
  const locate = () => {
    if (!navigator.geolocation) return setMsg('This browser cannot share a location. Pick the nearest town.')
    setMsg('Finding your location…')
    navigator.geolocation.getCurrentPosition(
      (p) => { setGps({ lat: +p.coords.latitude.toFixed(5), lng: +p.coords.longitude.toFixed(5) }); setMsg('Location found.') },
      () => setMsg('Location was not shared. Pick the nearest town instead.'),
      { enableHighAccuracy: false, timeout: 15000 },
    )
  }
  const point = gps || { lat: TOWNS[town][0], lng: TOWNS[town][1] }
  const ui = (
    <Field label="Location" hint={gps ? `Using your location (${gps.lat}, ${gps.lng}).` : 'Nearest town is used until you share your location.'}>
      <div className="flex flex-wrap gap-2">
        <select className={`${field} max-w-xs`} value={town} onChange={(e) => { setTown(e.target.value); setGps(null) }}>
          {Object.keys(TOWNS).map((t) => <option key={t}>{t}</option>)}
        </select>
        <Btn type="button" tone="light" onClick={locate}><LocateFixed size={15} /> Use my location</Btn>
      </div>
      {msg && <span className="mt-1 block text-xs text-stone-500" role="status">{msg}</span>}
    </Field>
  )
  return { point, town, ui }
}

const toggle = (xs, x) => (xs.includes(x) ? xs.filter((y) => y !== x) : [...xs, x])

function Chips({ options, value, onChange }) {
  return (
    <div className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button type="button" key={o} onClick={() => onChange(toggle(value, o))} aria-pressed={value.includes(o)}
          className={`rounded-full px-3 py-1.5 text-sm font-semibold ${value.includes(o) ? 'bg-leaf-600 text-white' : 'bg-stone-100 text-stone-700'}`}>{o}</button>
      ))}
    </div>
  )
}

const toE164 = (s) => {
  const d = (s || '').replace(/\D/g, '')
  return d.length === 10 ? '+91' + d : '+' + d
}

/** Google accounts have no number yet: SMS / WhatsApp alerts and payment receipts need one. */
function PhoneField({ user, value, onChange }) {
  if (user.phone) return null
  return (
    <Field label="Mobile number" hint="For alerts about your loads and payments. We never show it publicly.">
      <input className={field} type="tel" inputMode="tel" autoComplete="tel" required pattern="[0-9 +]{10,16}"
        placeholder="98765 43210" value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  )
}

async function finish(path, body, onDone) {
  const me = await send(path, 'POST', body)
  auth.setUser(me.user) // the API reads the role from the database, so the current token keeps working
  onDone?.(me)
}

export function FarmerOnboarding({ user, onDone }) {
  const [name, setName] = useState(user.name || '')
  const [village, setVillage] = useState('')
  const [district, setDistrict] = useState('Chittoor')
  const [crops, setCrops] = useState(['Tomato'])
  const [acres, setAcres] = useState('')
  const [fpoId, setFpoId] = useState('')
  const [phone, setPhone] = useState('')
  const [fpos, setFpos] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const loc = useLocation('Madanapalle')
  useEffect(() => { api('/api/v1/fpos', { auth: false }).then(setFpos).catch(() => setFpos([])) }, [])
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await finish('/api/v1/me/onboarding/farmer', {
        name: name.trim(), village: village.trim(), district: district.trim(), location: loc.point, crops,
        landAcres: acres ? Number(acres) : null, fpoId: fpoId || null, phone: user.phone ? undefined : toE164(phone),
      }, onDone)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  return (
    <Page eyebrow="Farmer" title="Set up your farmer account" sub="Takes a minute. Your FPO approves your membership." actions={<SignOut />}>
      <Panel className="max-w-2xl">
        <form onSubmit={submit} className="grid gap-4">
          <Field label="Your name"><input className={field} required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <PhoneField user={user} value={phone} onChange={setPhone} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Village"><input className={field} required maxLength={80} value={village} onChange={(e) => setVillage(e.target.value)} /></Field>
            <Field label="District"><input className={field} required maxLength={80} value={district} onChange={(e) => setDistrict(e.target.value)} /></Field>
          </div>
          {loc.ui}
          <Field label="Crops you grow"><Chips options={CROPS} value={crops} onChange={setCrops} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Land (acres, optional)"><input className={field} type="number" min="0" step="0.1" value={acres} onChange={(e) => setAcres(e.target.value)} /></Field>
            <Field label="Your FPO (optional)">
              <select className={field} value={fpoId} onChange={(e) => setFpoId(e.target.value)}>
                <option value="">Not a member / choose later</option>
                {fpos.map((f) => <option key={f.id} value={f.id}>{f.name}{f.district ? ` · ${f.district}` : ''}</option>)}
              </select>
            </Field>
          </div>
          {err && <ErrorState error={err} />}
          <Btn busy={busy} tone="green" disabled={!crops.length}>Save and continue</Btn>
        </form>
      </Panel>
    </Page>
  )
}

export function BuyerOnboarding({ user, onDone }) {
  const [name, setName] = useState(user.name || '')
  const [business, setBusiness] = useState('')
  const [type, setType] = useState('retail')
  const [crops, setCrops] = useState(['Tomato'])
  const [grades, setGrades] = useState(['A', 'B'])
  const [gstin, setGstin] = useState('')
  const [hours, setHours] = useState('2')
  const [phone, setPhone] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const loc = useLocation('Bengaluru')
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await finish('/api/v1/me/onboarding/buyer', {
        name: name.trim(), businessName: business.trim(), type, city: loc.town, location: loc.point,
        acceptedCrops: crops, acceptedGrades: grades, receiveHours: Number(hours) || 2,
        gstin: gstin.trim().toUpperCase() || null, phone: user.phone ? undefined : toE164(phone),
      }, onDone)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  return (
    <Page eyebrow="Buyer" title="Set up your buyer account" sub="An FPO verifies your business before loads are sent to you." actions={<SignOut />}>
      <Panel className="max-w-2xl">
        <form onSubmit={submit} className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Your name"><input className={field} required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Business name"><input className={field} required minLength={2} maxLength={160} value={business} onChange={(e) => setBusiness(e.target.value)} /></Field>
          </div>
          <PhoneField user={user} value={phone} onChange={setPhone} />
          <Field label="Business type">
            <select className={field} value={type} onChange={(e) => setType(e.target.value)}>
              {Object.entries(BUYER_TYPES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
            </select>
          </Field>
          {loc.ui}
          <Field label="Crops you buy"><Chips options={CROPS} value={crops} onChange={setCrops} /></Field>
          <Field label="Grades you accept"><Chips options={['A', 'B', 'C']} value={grades} onChange={setGrades} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="GSTIN (optional)"><input className={field} pattern="[0-9A-Za-z]{15}" maxLength={15} value={gstin} onChange={(e) => setGstin(e.target.value)} /></Field>
            <Field label="Hours you need to receive a load"><input className={field} type="number" min="0" max="72" value={hours} onChange={(e) => setHours(e.target.value)} /></Field>
          </div>
          {err && <ErrorState error={err} />}
          <Btn busy={busy} tone="green" disabled={!crops.length || !grades.length}>Save and continue</Btn>
        </form>
      </Panel>
    </Page>
  )
}
