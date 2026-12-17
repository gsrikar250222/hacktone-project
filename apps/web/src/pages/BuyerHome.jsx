import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, MapPin, PackageCheck, PlusCircle, Wallet, XCircle } from 'lucide-react'
import { api, send } from '../lib/api'
import { fmt, when } from '../lib/labels'
import { Badge, Btn, Field, Kpi, Page, Panel, RoleGate, SignOut, field } from '../components/portal'
import { Empty, ErrorState, Loading } from '../components/states'
import { BuyerOnboarding } from './Onboarding'
import { InstallApp } from '../components/extras'

/* Buyer dashboard on the live API: loads to confirm, stuck lots nearby, capacity offers, payments, reliability. */

const LOAD_STATUS = {
  assigned: 'Assigned', picked_up: 'On the way', delivered: 'Delivered', rejected_at_delivery: 'Rejected at delivery',
  cancelled: 'Cancelled', lapsed: 'Lapsed (not confirmed in time)', disputed: 'Disputed',
}
const PAY_TONE = { pending: 'bg-sun-300 text-soil-900', claimed: 'bg-sky-100 text-sky-800', paid: 'bg-leaf-100 text-leaf-800', disputed: 'bg-tomato-100 text-tomato-700' }
let cfScript
const loadCashfree = () => (cfScript ||= new Promise((resolve, reject) => {
  if (window.Cashfree) return resolve(window.Cashfree)
  const el = document.createElement('script')
  el.src = 'https://sdk.cashfree.com/js/v3/cashfree.js'
  el.async = true
  el.onload = () => resolve(window.Cashfree)
  el.onerror = () => { cfScript = null; reject(new Error('Could not load the payment page. Check your connection.')) }
  document.head.appendChild(el)
}))

/** Pay through the platform: the API creates a Cashfree order, Cashfree's hosted checkout takes the money
 * (UPI, cards, net banking) and sends the buyer back here with ?cf_order=… */
async function payOnline(paymentId) {
  const co = await send(`/api/v1/payments/${paymentId}/checkout`, 'POST')
  const Cashfree = await loadCashfree()
  await Cashfree({ mode: co.mode }).checkout({ paymentSessionId: co.paymentSessionId, redirectTarget: '_self' })
}

/** Back from Cashfree: ask the API to read the order's status, then tidy the address bar. */
function useCashfreeReturn(onDone) {
  const [notice, setNotice] = useState(null)
  useEffect(() => {
    const order = new URLSearchParams(window.location.search).get('cf_order')
    if (!order) return
    window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    send(`/api/v1/payments/gateway/${encodeURIComponent(order)}/refresh`, 'POST')
      .then((r) => setNotice(r.status === 'paid'
        ? { ok: true, text: 'Payment received. The farmer has been told.' }
        : { ok: false, text: 'The payment is not complete yet. If money left your account, it will show here once the bank confirms it.' }))
      .catch((e) => setNotice({ ok: false, text: e.message }))
      .finally(onDone)
  }, [onDone])
  return notice
}

const BAND_TONE = { strong: 'text-leaf-700', fair: 'text-sun-500', weak: 'text-tomato-600', new: 'text-stone-500' }

export default function BuyerHome() {
  return <RoleGate role="buyer" title="Buyer dashboard">{(user) => <BuyerGate user={user} />}</RoleGate>
}

function BuyerGate({ user }) {
  const [me, setMe] = useState(null)
  const [err, setErr] = useState('')
  const load = useCallback(() => api('/api/v1/me').then((m) => { setMe(m); setErr('') }).catch((e) => setErr(e.message)), [])
  useEffect(() => { load() }, [load, user.role])
  if (err) return <Page title="Buyer dashboard"><ErrorState error={err} retry={load} /></Page>
  if (!me) return <Page title="Buyer dashboard"><Loading /></Page>
  if (!me.buyer) return <BuyerOnboarding user={me.user} onDone={setMe} />
  return <BuyerDashboard me={me} />
}

function useData(path) {
  const [s, set] = useState({ data: null, error: null })
  const load = useCallback(() => api(path).then((data) => set({ data, error: null }))
    .catch((e) => set((x) => ({ ...x, error: e.status === 0 ? 'You are offline.' : e.message }))), [path])
  useEffect(() => { load() }, [load])
  return { ...s, reload: load }
}

function BuyerDashboard({ me }) {
  const b = me.buyer
  const loads = useData('/api/v1/loads')
  const surplus = useData('/api/v1/surplus?radiusKm=300&sort=urgency')
  const offers = useData('/api/v1/offers')
  const payments = useData('/api/v1/payments')
  const rel = useData('/api/v1/buyer/reliability')
  const [posting, setPosting] = useState(false)
  const payNotice = useCashfreeReturn(payments.reload)

  const toConfirm = (loads.data || []).filter((l) => l.status === 'assigned' && !l.buyerConfirmed)
  const due = (payments.data || []).filter((p) => p.status === 'pending')
  const openOffers = (offers.data || []).filter((o) => o.status === 'open')
  const r = rel.data

  return (
    <Page eyebrow="Buyer dashboard" title={b.businessName} sub={`${b.city} · buys ${b.acceptedCrops.join(', ')} · grades ${b.acceptedGrades.join(', ')}`}
      actions={<><Btn tone="green" onClick={() => setPosting((x) => !x)}><PlusCircle size={15} /> Post capacity</Btn><InstallApp /><SignOut /></>}>
      {!b.verified && <p className="mb-4 rounded-2xl bg-sun-300/30 p-3 text-sm">Your business is waiting for an FPO to verify it. Until then you can see lots, but loads and lot offers need verification.</p>}
      {payNotice && <p role="status" className={`mb-4 rounded-2xl p-3 text-sm ${payNotice.ok ? 'bg-leaf-100 text-leaf-800' : 'bg-sun-300/30'}`}>{payNotice.text}</p>}
      {posting && <PostOffer buyer={b} onDone={() => { setPosting(false); offers.reload() }} onCancel={() => setPosting(false)} />}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Loads waiting for your confirmation" value={loads.data ? toConfirm.length : '…'} tone={toConfirm.length ? 'text-tomato-600' : 'text-soil-900'} />
        <Kpi label="Payments to make" value={payments.data ? fmt(due.reduce((s, p) => s + p.amount, 0)) : '…'} hint={payments.data ? `${due.length} pending` : null} />
        <Kpi label="Open capacity offers" value={offers.data ? openOffers.length : '…'} hint={offers.data && openOffers.length ? `${openOffers.reduce((s, o) => s + o.remainingKg, 0).toLocaleString('en-IN')} kg left` : null} />
        <Kpi label="Reliability score" value={r ? (r.score ?? 'New') : '…'} tone={BAND_TONE[r?.band] || 'text-soil-900'} hint={r ? `${r.loadsDelivered} delivered · ${r.loadsCancelled} cancelled (${r.windowDays} days)` : null} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.5fr_1fr]">
        <Panel title="My loads" right={<PackageCheck size={18} className="text-leaf-600" />}>
          {loads.error ? <ErrorState error={loads.error} retry={loads.reload} /> : !loads.data ? <Loading rows={2} />
            : loads.data.length === 0 ? <Empty>No loads yet. When a farmer accepts a plan that includes your capacity, the load appears here for you to confirm.</Empty>
              : <div className="space-y-3">{loads.data.map((l) => <LoadRow key={l.id} l={l} onChange={() => { loads.reload(); payments.reload() }} />)}</div>}
        </Panel>
        <div className="grid content-start gap-5">
          <Panel title="Payments" right={<Wallet size={18} className="text-leaf-600" />}>
            {payments.error ? <ErrorState error={payments.error} retry={payments.reload} /> : !payments.data ? <Loading rows={1} />
              : payments.data.length === 0 ? <Empty>No payments yet. A payment is created when a load is delivered.</Empty>
                : <div className="space-y-2">{payments.data.slice(0, 8).map((p) => <PaymentRow key={p.id} p={p} onChange={payments.reload} />)}</div>}
          </Panel>
          <Panel title="My capacity offers">
            {offers.error ? <ErrorState error={offers.error} retry={offers.reload} /> : !offers.data ? <Loading rows={1} />
              : offers.data.length === 0 ? <Empty>No offers yet. Post how much you can take and at what price; DARE uses it to rescue lots.</Empty> : (
                <ul className="space-y-2 text-sm">{offers.data.slice(0, 8).map((o) => (
                  <li key={o.id} className="flex items-center justify-between gap-2 rounded-xl bg-stone-50 p-3">
                    <span><b>{o.crop}</b> · {o.remainingKg.toLocaleString('en-IN')} of {o.capacityKg.toLocaleString('en-IN')} kg
                      <span className="block text-xs text-stone-500">{['A', 'B', 'C'].filter((g) => o.pricesPerKg[g] != null).map((g) => `${g} ₹${o.pricesPerKg[g]}/kg`).join(' · ')} · until {when(o.validUntil)}</span></span>
                    <Badge tone={o.status === 'open' ? 'bg-leaf-100 text-leaf-800' : undefined}>{o.status}</Badge>
                  </li>))}</ul>)}
          </Panel>
        </div>
      </div>

      <Panel title="Stuck lots near you" right={<MapPin size={18} className="text-leaf-600" />} className="mt-5">
        {surplus.error ? <ErrorState error={surplus.error} retry={surplus.reload} /> : !surplus.data ? <Loading rows={1} />
          : surplus.data.length === 0 ? <Empty>No stuck lots within 300 km right now. You get a notification when one is reported.</Empty> : (
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">{surplus.data.map((s) => <LotCard key={s.caseId} s={s} buyer={b} onChange={() => { surplus.reload(); offers.reload() }} />)}</div>)}
      </Panel>
    </Page>
  )
}

function useAction(onChange) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async (fn) => { setBusy(true); setErr(''); try { await fn(); await onChange?.(); return true } catch (e) { setErr(e.message); return false } finally { setBusy(false) } }
  return { busy, err, run }
}

function LoadRow({ l, onChange }) {
  const { busy, err, run } = useAction(onChange)
  const [cancelling, setCancelling] = useState(false)
  const [reason, setReason] = useState('')
  const pending = l.status === 'assigned' && !l.buyerConfirmed
  return (
    <div className="rounded-2xl border border-stone-100 bg-stone-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-semibold">{l.crop || 'Produce'} · {l.kg.toLocaleString('en-IN')} kg <span className="font-mono text-xs text-stone-500">{l.caseNo}</span></div>
          <div className="text-xs text-stone-500">From {l.village || 'farm'}{l.confirmBy && pending ? ` · confirm by ${when(l.confirmBy)}` : ''}{l.eta ? ` · ETA ${when(l.eta)}` : ''}</div>
        </div>
        <Badge tone={pending ? 'bg-sun-300 text-soil-900' : l.status === 'delivered' ? 'bg-leaf-100 text-leaf-800' : undefined}>{pending ? 'Confirm now' : LOAD_STATUS[l.status] || l.status}</Badge>
      </div>
      {pending && !cancelling && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Btn tone="green" busy={busy} onClick={() => run(() => send(`/api/v1/loads/${l.id}/confirm`, 'POST'))}><CheckCircle2 size={15} /> Confirm load</Btn>
          <Btn tone="red" onClick={() => setCancelling(true)}><XCircle size={15} /> Cannot take it</Btn>
        </div>
      )}
      {cancelling && (
        <form className="mt-3 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); run(() => send(`/api/v1/loads/${l.id}/cancel`, 'POST', { reason: reason.trim() })).then((ok) => ok && setCancelling(false)) }}>
          <input className={`${field} max-w-sm`} required minLength={3} maxLength={200} placeholder="Why? The farmer gets a new plan at once." value={reason} onChange={(e) => setReason(e.target.value)} />
          <Btn tone="red" busy={busy}>Cancel load</Btn>
          <Btn type="button" tone="light" onClick={() => setCancelling(false)}>Back</Btn>
        </form>
      )}
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
    </div>
  )
}

function PaymentRow({ p, onChange }) {
  const { busy, err, run } = useAction(onChange)
  const [open, setOpen] = useState(false)
  const [method, setMethod] = useState('upi')
  const [ref, setRef] = useState('')
  return (
    <div className="rounded-xl bg-stone-50 p-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span><b>{fmt(p.amount)}</b> · {p.caseNo || 'Load'}<span className="block text-xs text-stone-500">{p.paidAt ? `Paid ${when(p.paidAt)}` : `Created ${when(p.createdAt)}`}</span></span>
        <Badge tone={PAY_TONE[p.status]}>{p.status === 'claimed' ? 'Waiting for farmer' : p.status === 'paid' && p.method === 'cashfree' ? 'paid online' : p.status}</Badge>
      </div>
      {p.payOnline && !open && (
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <Btn tone="green" busy={busy} onClick={() => run(() => payOnline(p.id))}><Wallet size={15} /> Pay {fmt((p.duePaise || 0) / 100)} now</Btn>
          <span className="text-xs text-stone-500">UPI, card or net banking through Panta Mitra (Cashfree)</span>
        </div>
      )}
      {p.status === 'pending' && !p.payOnline && !open && <button className="mt-2 text-sm font-semibold text-leaf-700 underline" onClick={() => setOpen(true)}>I have paid</button>}
      {open && (
        <form className="mt-2 grid gap-2" onSubmit={(e) => { e.preventDefault(); run(() => send(`/api/v1/payments/${p.id}/paid`, 'POST', { method, reference: ref.trim() })).then((ok) => ok && setOpen(false)) }}>
          <div className="flex gap-2">
            <select className={field} value={method} onChange={(e) => setMethod(e.target.value)}><option value="upi">UPI</option><option value="bank_transfer">Bank transfer</option><option value="cash">Cash</option><option value="other">Other</option></select>
            <input className={field} required minLength={3} maxLength={80} placeholder="Reference (UTR)" value={ref} onChange={(e) => setRef(e.target.value)} />
          </div>
          <Btn tone="green" busy={busy}>Save</Btn>
        </form>
      )}
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
    </div>
  )
}

function LotCard({ s, buyer, onChange }) {
  const { busy, err, run } = useAction(onChange)
  const [open, setOpen] = useState(false)
  const [done, setDone] = useState('')
  const [prices, setPrices] = useState({ A: '', B: '', C: '' })
  const [kg, setKg] = useState(String(s.qtyKg))
  const grade = s.grade ? ['A', 'B', 'C'].filter((g) => s.grade[g]).map((g) => `${g} ${Math.round(s.grade[g])}%`).join(' · ') : 'Not graded yet'
  const submit = (e) => {
    e.preventDefault()
    const body = { capacityKg: Number(kg), validHours: 12, pricesPerKg: Object.fromEntries(Object.entries(prices).filter(([, v]) => v !== '').map(([g, v]) => [g, Number(v)])) }
    run(async () => { const r = await send(`/api/v1/surplus/${s.caseId}/offer`, 'POST', body); setDone(r.planUpdated ? 'Offer sent. The farmer got an improved plan.' : 'Offer sent. It did not beat the current plan yet.') })
      .then((ok) => ok && setOpen(false))
  }
  return (
    <div className="rounded-2xl border border-stone-100 bg-stone-50 p-4 text-sm">
      <div className="flex items-center justify-between"><b>{s.crop} · {s.qtyKg.toLocaleString('en-IN')} kg</b><span className="font-mono text-xs text-stone-500">{s.caseNo}</span></div>
      <div className="mt-1 text-stone-600">{[s.village, s.district].filter(Boolean).join(', ')} · {Math.round(s.distanceKm)} km{s.locationApproximate ? ' (approx.)' : ''}</div>
      <div className="text-stone-600">{grade}{s.hoursLeft != null ? ` · ${Math.round(s.hoursLeft)} h before spoilage` : ''}</div>
      {done && <p className="mt-2 text-leaf-700">{done}</p>}
      {!open && buyer.verified && <button className="mt-2 font-semibold text-leaf-700 underline" onClick={() => setOpen(true)}>Make an offer</button>}
      {open && (
        <form className="mt-3 grid gap-2" onSubmit={submit}>
          <div className="grid grid-cols-3 gap-2">
            {['A', 'B', 'C'].map((g) => <Field key={g} label={`₹/kg ${g}`}><input className={field} type="number" min="0" step="0.5" value={prices[g]} onChange={(e) => setPrices((p) => ({ ...p, [g]: e.target.value }))} /></Field>)}
          </div>
          <Field label="Kg you can take"><input className={field} type="number" required min="1" value={kg} onChange={(e) => setKg(e.target.value)} /></Field>
          <div className="flex gap-2"><Btn tone="green" busy={busy} disabled={!Object.values(prices).some((v) => v !== '')}>Send offer</Btn><Btn type="button" tone="light" onClick={() => setOpen(false)}>Cancel</Btn></div>
        </form>
      )}
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
    </div>
  )
}

function PostOffer({ buyer, onDone, onCancel }) {
  const { busy, err, run } = useAction(onDone)
  const [crop, setCrop] = useState(buyer.acceptedCrops[0] || 'Tomato')
  const [kg, setKg] = useState('')
  const [hours, setHours] = useState('24')
  const [prices, setPrices] = useState({ A: '', B: '', C: '' })
  const submit = (e) => {
    e.preventDefault()
    run(() => send('/api/v1/offers', 'POST', {
      crop, capacityKg: Number(kg), validHours: Number(hours),
      pricesPerKg: Object.fromEntries(Object.entries(prices).filter(([g, v]) => v !== '' && buyer.acceptedGrades.includes(g)).map(([g, v]) => [g, Number(v)])),
    }))
  }
  return (
    <Panel title="Post capacity" className="mb-5">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-3">
        <Field label="Crop"><select className={field} value={crop} onChange={(e) => setCrop(e.target.value)}>{buyer.acceptedCrops.map((c) => <option key={c}>{c}</option>)}</select></Field>
        <Field label="Kg you can take"><input className={field} type="number" required min="1" max="500000" value={kg} onChange={(e) => setKg(e.target.value)} /></Field>
        <Field label="Valid for (hours)"><input className={field} type="number" required min="1" max="336" value={hours} onChange={(e) => setHours(e.target.value)} /></Field>
        {buyer.acceptedGrades.map((g) => <Field key={g} label={`Price for grade ${g} (₹/kg)`}><input className={field} type="number" min="0" step="0.5" value={prices[g]} onChange={(e) => setPrices((p) => ({ ...p, [g]: e.target.value }))} /></Field>)}
        {err && <div className="sm:col-span-3"><ErrorState error={err} /></div>}
        <div className="flex gap-2 sm:col-span-3"><Btn tone="green" busy={busy} disabled={!Object.values(prices).some((v) => v !== '')}>Post offer</Btn><Btn type="button" tone="light" onClick={onCancel}>Cancel</Btn></div>
      </form>
    </Panel>
  )
}
