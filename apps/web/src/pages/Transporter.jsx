// Transporter portal (works on a phone browser): register with an FPO, see loads that need a truck, quote,
// accept trips, post trip updates with photos, and see earnings and performance.
import { useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { Camera, CheckCircle2, Clock, IndianRupee, MapPin, Truck } from 'lucide-react'
import { api, apiEnabled, fmtINR } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Card, ErrorBox, Skeleton, useLoad } from './Fpo'

const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`)
const rupees = (p) => fmtINR((p || 0) / 100)
const when = (d) => (d ? new Date(d).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—')
const STEP_LABEL = { accept: 'Accept trip', at_pickup: 'Reached pickup', departed: 'Left with the load', at_drop: 'Reached buyer', handed_over: 'Handed over' }
const input = 'w-full rounded-lg border border-stone-300 px-3 py-2'

function Btn({ children, busy, tone = 'dark', ...p }) {
  const cls = tone === 'dark' ? 'bg-soil-900 text-white' : tone === 'green' ? 'bg-leaf-600 text-white' : tone === 'red' ? 'bg-tomato-100 text-tomato-700' : 'bg-stone-100 text-soil-900'
  return <button {...p} disabled={busy || p.disabled} className={`inline-flex min-h-[44px] items-center justify-center gap-1 rounded-xl px-4 text-sm font-semibold disabled:opacity-50 ${cls}`}>{busy ? '…' : children}</button>
}

function Layout({ title, children }) {
  return (
    <section className="mx-auto max-w-3xl px-4 pb-24 pt-28">
      <div className="flex items-center gap-2 text-leaf-700"><Truck size={18} /><span className="text-sm font-semibold uppercase tracking-widest">Transporter</span><Link to="/map" className="ml-auto text-sm font-semibold underline">Map</Link></div>
      <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight">{title}</h1>
      <div className="mt-6 space-y-4">{children}</div>
    </section>
  )
}

export default function TransporterPage() {
  const { user, ready } = useAuth()
  if (!apiEnabled) return <Layout title="Transporter portal"><p className="text-stone-600">The transporter portal needs the Panta Mitra server, and this website is not connected to it.</p></Layout>
  if (!ready) return <Layout title=""><Skeleton /></Layout>
  if (!user) return <Navigate to="/login" replace />
  if (!user.role) return <Register />
  if (user.role !== 'transporter') return <Layout title="Not available"><p>This portal is for transporters.</p></Layout>
  return <Portal />
}

function Register() {
  const fpos = useLoad('/api/v1/fpos')
  const [f, setF] = useState({ name: '', fpoId: '', ratePerKm: 20, vehicleNo: '', vehicleType: 'Tata Ace', capacityKg: 1500 })
  const [loc, setLoc] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const locate = () => navigator.geolocation?.getCurrentPosition(
    (p) => setLoc({ lat: p.coords.latitude, lng: p.coords.longitude }), () => setErr('Location permission denied. Allow it to register your base location.'))
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      await api('/api/v1/me/onboarding/transporter', { method: 'POST', body: {
        name: f.name, fpoId: f.fpoId, ratePerKm: Number(f.ratePerKm), baseLocation: loc,
        vehicles: [{ vehicleNo: f.vehicleNo.toUpperCase().replace(/\s/g, ''), vehicleType: f.vehicleType, capacityKg: Number(f.capacityKg) }] } })
      window.location.reload()
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  return (
    <Layout title="Register as a transporter">
      <Card>
        <form onSubmit={submit} className="grid gap-3 text-sm">
          <label>Your name or company<input required minLength={2} className={input} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label>FPO you work with
            <select required className={input} value={f.fpoId} onChange={(e) => setF({ ...f, fpoId: e.target.value })}>
              <option value="">Choose…</option>
              {(fpos.data || []).map((x) => <option key={x.id} value={x.id}>{x.name} · {x.district}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-3 gap-2">
            <label>Vehicle no.<input required placeholder="AP03TX1234" className={input} value={f.vehicleNo} onChange={(e) => setF({ ...f, vehicleNo: e.target.value })} /></label>
            <label>Type<input required className={input} value={f.vehicleType} onChange={(e) => setF({ ...f, vehicleType: e.target.value })} /></label>
            <label>Capacity kg<input required type="number" min={100} className={input} value={f.capacityKg} onChange={(e) => setF({ ...f, capacityKg: e.target.value })} /></label>
          </div>
          <label>Rate per km (₹)<input type="number" min={0} className={input} value={f.ratePerKm} onChange={(e) => setF({ ...f, ratePerKm: e.target.value })} /></label>
          <div className="flex items-center gap-2">
            <Btn type="button" tone="light" onClick={locate}><MapPin size={14} /> {loc ? 'Location set' : 'Use my location as base'}</Btn>
            {loc && <CheckCircle2 size={16} className="text-leaf-600" />}
          </div>
          {err && <p role="alert" className="text-tomato-700">{err}</p>}
          <Btn busy={busy} disabled={!loc}>Register</Btn>
          <p className="text-xs text-stone-500">The FPO checks your vehicle and documents before you can quote. Farmers' names and phone numbers are never shown to transporters.</p>
        </form>
      </Card>
    </Layout>
  )
}

function Portal() {
  const profile = useLoad('/api/v1/transporter/profile')
  const [tab, setTab] = useState('trips')
  const p = profile.data
  if (profile.error) return <Layout title="Transporter"><ErrorBox error={profile.error} /></Layout>
  if (!p) return <Layout title="Transporter"><Skeleton /></Layout>
  const tabCls = (k) => `rounded-full px-3 py-1.5 text-sm font-semibold ${tab === k ? 'bg-soil-900 text-white' : 'bg-white text-stone-600'}`
  return (
    <Layout title={p.name}>
      <p className="text-sm text-stone-600">{p.fpoName} · {p.vehicles.map((v) => `${v.vehicleNo} (${v.capacityKg} kg)`).join(', ')}</p>
      {p.status !== 'verified' ? (
        <Card><p className="flex items-center gap-2"><Clock size={16} className="text-sun-500" />{p.status === 'pending' ? 'Waiting for your FPO to verify your account. You can quote and take trips after that.' : 'Your account is suspended. Contact your FPO.'}</p></Card>
      ) : <>
        <nav className="flex gap-2" aria-label="Transporter">
          <button className={tabCls('trips')} onClick={() => setTab('trips')}>My trips</button>
          <button className={tabCls('requests')} onClick={() => setTab('requests')}>Loads needing a truck</button>
          <button className={tabCls('money')} onClick={() => setTab('money')}>Earnings</button>
        </nav>
        {tab === 'trips' ? <Trips /> : tab === 'requests' ? <Requests vehicles={p.vehicles} /> : <Money />}
      </>}
    </Layout>
  )
}

function Requests({ vehicles }) {
  const { data, error, reload } = useLoad('/api/v1/transporter/requests')
  const [form, setForm] = useState({})
  const [busy, setBusy] = useState(null)
  const [msg, setMsg] = useState({})
  if (error) return <ErrorBox error={error} retry={reload} />
  if (!data) return <Skeleton />
  if (!data.length) return <Card><p className="text-sm text-stone-600">No confirmed loads need a truck right now.</p></Card>
  const send = async (r) => {
    const v = form[r.shipmentId] || {}
    setBusy(r.shipmentId); setMsg({})
    try {
      await api('/api/v1/transporter/quotes', { method: 'POST', headers: { 'Idempotency-Key': newKey() }, body: {
        shipmentId: r.shipmentId, vehicleNo: v.vehicleNo || vehicles[0].vehicleNo,
        tripCostPaise: Math.round(Number(v.cost) * 100), hoursToDrop: Number(v.hours || 3) } })
      setMsg({ [r.shipmentId]: 'Quote sent to the FPO.' }); await reload()
    } catch (e) { setMsg({ [r.shipmentId]: e.message }) } finally { setBusy(null) }
  }
  return data.map((r) => (
    <Card key={r.shipmentId} title={`${r.caseNo} · ${r.crop} ${r.kg.toLocaleString('en-IN')} kg`}>
      <p className="text-sm">{r.pickupVillage || '—'} → {r.dropCity || '—'}</p>
      <p className="text-xs text-stone-500">Spoils by {when(r.spoilsBy)} · plan budget for the truck {rupees(r.plannedTripPaise)}</p>
      {r.myOpenQuote ? <p className="mt-2 text-sm font-semibold text-leaf-700">You have an open quote on this route.</p> : (
        <form className="mt-3 grid grid-cols-3 gap-2 text-sm" onSubmit={(e) => { e.preventDefault(); send(r) }}>
          <select aria-label="Vehicle" className={input} onChange={(e) => setForm({ ...form, [r.shipmentId]: { ...form[r.shipmentId], vehicleNo: e.target.value } })}>
            {vehicles.map((v) => <option key={v.vehicleNo} value={v.vehicleNo}>{v.vehicleNo} · {v.capacityKg} kg</option>)}
          </select>
          <input aria-label="Trip price in rupees" required type="number" min={1} placeholder="Trip ₹" className={input}
            onChange={(e) => setForm({ ...form, [r.shipmentId]: { ...form[r.shipmentId], cost: e.target.value } })} />
          <input aria-label="Hours to reach the buyer" type="number" min={0.5} step={0.5} placeholder="Hours" className={input}
            onChange={(e) => setForm({ ...form, [r.shipmentId]: { ...form[r.shipmentId], hours: e.target.value } })} />
          <div className="col-span-3"><Btn busy={busy === r.shipmentId}><IndianRupee size={14} /> Send quote</Btn></div>
        </form>
      )}
      {msg[r.shipmentId] && <p role="status" className="mt-2 text-sm">{msg[r.shipmentId]}</p>}
    </Card>
  ))
}

function Trips() {
  const { data, error, reload } = useLoad('/api/v1/transporter/trips')
  const [busy, setBusy] = useState(null)
  const [msg, setMsg] = useState({})
  const [photo, setPhoto] = useState({})
  if (error) return <ErrorBox error={error} retry={reload} />
  if (!data) return <Skeleton />
  if (!data.length) return <Card><p className="text-sm text-stone-600">No trips yet. Quote on loads that need a truck; the FPO books you with your quote.</p></Card>
  const call = async (t, path, body) => {
    setBusy(t.shipmentId); setMsg({})
    try { await api(path, { method: 'POST', body, headers: { 'Idempotency-Key': newKey() } }); setPhoto({}); await reload() }
    catch (e) { setMsg({ [t.shipmentId]: e.message }) } finally { setBusy(null) }
  }
  const upload = async (t, file) => {
    const fd = new FormData(); fd.append('file', file)
    setBusy(t.shipmentId)
    try { const r = await api('/api/v1/transporter/photos', { method: 'POST', body: fd }); setPhoto({ ...photo, [t.shipmentId]: r.key }) }
    catch (e) { setMsg({ [t.shipmentId]: e.message }) } finally { setBusy(null) }
  }
  return data.map((t) => (
    <Card key={t.shipmentId} title={`${t.caseNo} · ${t.crop} ${t.kg.toLocaleString('en-IN')} kg`}>
      <p className="text-sm">{t.pickupVillage || '—'} → {t.buyerName ? `${t.buyerName}, ` : ''}{t.dropCity || '—'} · {t.vehicleNo || '—'} · {rupees(t.tripCostPaise)}</p>
      {t.events.length > 0 && <ul className="mt-2 space-y-1 text-xs text-stone-600">{t.events.map((e) => <li key={e.kind}>✓ {STEP_LABEL[e.kind]} · {when(e.at)}{e.photos.length ? ` · ${e.photos.length} photo` : ''}</li>)}</ul>}
      {t.nextStep === 'accept' ? (
        <div className="mt-3 flex gap-2">
          <Btn tone="green" busy={busy === t.shipmentId} onClick={() => call(t, `/api/v1/transporter/trips/${t.shipmentId}/accept`)}>Accept trip</Btn>
          <Btn tone="red" busy={busy === t.shipmentId} onClick={() => { const reason = window.prompt('Why can you not take this trip?'); if (reason) call(t, `/api/v1/transporter/trips/${t.shipmentId}/reject`, { reason }) }}>Reject</Btn>
        </div>
      ) : t.nextStep ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-1 rounded-xl bg-stone-100 px-4 text-sm font-semibold">
            <Camera size={14} /> {photo[t.shipmentId] ? 'Photo added' : 'Add photo'}
            <input type="file" accept="image/*" capture="environment" className="sr-only" onChange={(e) => e.target.files?.[0] && upload(t, e.target.files[0])} />
          </label>
          <Btn busy={busy === t.shipmentId} onClick={() => call(t, `/api/v1/transporter/trips/${t.shipmentId}/events`, { kind: t.nextStep, photos: photo[t.shipmentId] ? [photo[t.shipmentId]] : [] })}>{STEP_LABEL[t.nextStep]}</Btn>
        </div>
      ) : <p className="mt-2 text-sm font-semibold text-leaf-700">{['cancelled', 'lapsed'].includes(t.status) ? `Load ${t.status}` : 'Trip complete'}</p>}
      {msg[t.shipmentId] && <p role="alert" className="mt-2 text-sm text-tomato-700">{msg[t.shipmentId]}</p>}
    </Card>
  ))
}

function Money() {
  const earn = useLoad('/api/v1/transporter/earnings')
  const score = useLoad('/api/v1/transporter/score')
  return <>
    <div className="grid gap-4 sm:grid-cols-3">
      <Card><div className="text-2xl font-extrabold">{rupees(earn.data?.owedPaise)}</div><div className="text-sm text-stone-500">Earned (trip costs)</div></Card>
      <Card><div className="text-2xl font-extrabold text-leaf-700">{rupees(earn.data?.paidPaise)}</div><div className="text-sm text-stone-500">Recorded as paid</div></Card>
      <Card><div className="text-2xl font-extrabold">{score.data ? (score.data.score ?? 'New') : '…'}</div><div className="text-sm text-stone-500">Performance{score.data?.score != null ? ` · ${score.data.band}` : ''}</div></Card>
    </div>
    {earn.data && <p className="text-xs text-stone-500">{earn.data.note}</p>}
    {score.data && <p className="text-xs text-stone-500">{score.data.accepted} trips accepted, {score.data.rejected} rejected, {score.data.completed} completed with every update, {score.data.damageDisputes} damage disputes (last 180 days).</p>}
    <Link to="/" className="text-sm underline">Home</Link>
  </>
}
