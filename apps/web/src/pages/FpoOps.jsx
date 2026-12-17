import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Clock, Phone, Scale, Truck } from 'lucide-react'
import { api, fmtINR } from '../lib/api'
import { Card, ErrorBox, Guard, Shell, Skeleton, useLoad } from './Fpo'
import { ListingFacts } from './Listing'

/* FPO operations on the live API: the daily load board (triage, phone confirmation, truck booking, pickup
   weighing, acknowledgement for the farmer), disputes, payments due, transport quotes and farmer membership.
   Every action goes to the API's state machine; a retried click carries the same Idempotency-Key. */

const GRADES = ['A', 'B', 'C']
const paise = (p) => fmtINR((p ?? 0) / 100)
const when = (d) => (d ? new Date(d).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—')
const kgText = (m) => (m ? GRADES.filter((g) => m[g]).map((g) => `${g} ${m[g]}`).join(' · ') || '0' : '—')
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`)

/** One action button/form submit: one idempotency key per attempt of the same intent, error shown inline. */
function useAction(onDone) {
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState(null)
  const run = async (id, path, body, method = 'POST') => {
    setBusy(id); setError(null)
    try { await api(path, { method, body, headers: { 'Idempotency-Key': newKey() } }); await onDone?.() } catch (e) { setError({ id, text: e.message }) } finally { setBusy(null) }
  }
  return { busy, error, run }
}

const Btn = ({ children, busy, tone = 'dark', ...p }) => (
  <button {...p} disabled={busy || p.disabled}
    className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm font-semibold disabled:opacity-50 ${tone === 'dark' ? 'bg-soil-900 text-white' : tone === 'green' ? 'bg-leaf-600 text-white' : 'bg-stone-100 text-soil-900'}`}>
    {children}
  </button>
)
const Input = ({ label, ...p }) => (
  <label className="grid gap-1 text-xs font-semibold text-stone-600">{label}
    <input {...p} className="rounded-lg border border-stone-300 px-2 py-1.5 text-sm font-normal text-soil-900" />
  </label>
)
const Demo = ({ on }) => (on ? <span className="ml-2 rounded bg-stone-100 px-1.5 text-xs font-normal text-stone-500">sample record</span> : null)

function GradeInputs({ value, onChange, max }) {
  return (
    <div className="flex gap-2">
      {GRADES.filter((g) => (max ? max[g] : true)).map((g) => (
        <Input key={g} label={`Grade ${g} kg${max ? ` (plan ${max[g]})` : ''}`} type="number" min="0" inputMode="numeric" required
          value={value[g] ?? 0} onChange={(e) => onChange({ ...value, [g]: e.target.value })} />
      ))}
    </div>
  )
}
const toInts = (m) => Object.fromEntries(GRADES.map((g) => [g, Math.max(0, Math.round(Number(m[g] || 0)))]))

/* ── Today: triage queue + load board ── */
export function FpoOpsPage() {
  return <Guard>{() => <Ops />}</Guard>
}

const STAGES = [
  ['await_confirmation', 'Waiting for the buyer to confirm', Phone],
  ['book_truck', 'Confirmed: book a truck', Truck],
  ['weigh_pickup', 'Truck booked: weigh at pickup', Scale],
  ['in_transit', 'On the road', Truck],
  ['await_acknowledgement', 'Delivered: farmer to agree or dispute', Clock],
  ['dispute', 'Disputed', AlertTriangle],
]

function Ops() {
  const board = useLoad('/api/v1/fpo/shipments')
  const [now] = useState(() => Date.now())
  const cases = useLoad('/api/v1/fpo/cases?limit=200')
  const reload = async () => { await Promise.all([board.reload(), cases.reload()]) }
  const toTriage = useMemo(() => (cases.data?.items || []).filter((c) => !c.triagedAt && ['draft', 'searching', 'plan_ready', 'no_feasible_plan'].includes(c.status)), [cases.data])
  const attention = useMemo(() => (cases.data?.items || []).filter((c) => c.needsFpoAttention && !['rescued', 'cancelled', 'expired'].includes(c.status)), [cases.data])
  const groups = useMemo(() => Object.fromEntries(STAGES.map(([k]) => [k, (board.data || []).filter((r) => r.stage === k)])), [board.data])
  return (
    <Shell title="Today" actions={<Btn tone="light" onClick={reload}>Refresh</Btn>}>
      {(board.error || cases.error) && <ErrorBox error={board.error || cases.error} retry={reload} />}
      {(board.loading && !board.data) && <Skeleton />}
      {attention.length > 0 && (
        <Card title="Needs a person" className="mb-4 border-sun-400">
          <ul className="space-y-1 text-sm">{attention.map((c) => <li key={c.id}><Link className="font-semibold underline" to={`/fpo/cases/${c.id}`}>{c.caseNo}</Link>: {c.needsFpoAttention}</li>)}</ul>
        </Card>
      )}
      <Card title={`Triage (${toTriage.length})`} className="mb-4">
        {toTriage.length === 0 ? <p className="text-sm text-stone-500">Every open lot has been weighed and graded.</p>
          : <ul className="divide-y divide-stone-100">{toTriage.map((c) => <TriageRow key={c.id} c={c} onDone={reload} />)}</ul>}
      </Card>
      {board.data && board.data.length === 0 && <Card><p className="text-sm text-stone-500">No loads need anything right now.</p></Card>}
      <div className="grid gap-4">
        {STAGES.map(([k, label, Icon]) => groups[k]?.length > 0 && (
          <Card key={k} title={<span className="inline-flex items-center gap-2"><Icon size={18} /> {label} ({groups[k].length})</span>}>
            <ul className="divide-y divide-stone-100">{groups[k].map((r) => <LoadRow key={r.id} r={r} now={now} onDone={reload} />)}</ul>
          </Card>
        ))}
      </div>
    </Shell>
  )
}

const FIXABLE = [['qtyKg', 'Quantity'], ['crop', 'Crop'], ['variety', 'Variety'], ['harvestDate', 'Harvest date'], ['readyFrom', 'Pickup date'],
  ['packaging', 'Packaging'], ['expectedPricePerKg', 'Expected price'], ['minPricePerKg', 'Minimum price'], ['photos', 'Photos'],
  ['location', 'Location'], ['grade', 'Grade'], ['notes', 'Notes']]
function TriageRow({ c, onDone }) {
  const [open, setOpen] = useState(false)
  const g = c.aiGrade || { A: 50, B: 30, C: 20 }
  const [f, setF] = useState({ weighedKg: c.qtyKg, A: g.A, B: g.B, C: g.C, hoursLeft: '', note: '', decision: 'approve', reason: '', fields: [] })
  const { busy, error, run } = useAction(onDone)
  const sum = Number(f.A) + Number(f.B) + Number(f.C)
  const approve = f.decision === 'approve'
  const submit = (e) => {
    e.preventDefault()
    if (!approve) return run(c.id, `/api/v1/fpo/cases/${c.id}/triage`, { decision: f.decision, reason: f.reason, fields: f.fields })
    const body = { weighedKg: Math.round(Number(f.weighedKg)), grade: { A: Number(f.A), B: Number(f.B), C: Number(f.C) }, note: f.note || null }
    if (f.hoursLeft) body.hoursLeft = Number(f.hoursLeft)
    run(c.id, `/api/v1/fpo/cases/${c.id}/triage`, body)
  }
  const v = c.verification?.status
  const toggle = (k) => setF({ ...f, fields: f.fields.includes(k) ? f.fields.filter((x) => x !== k) : [...f.fields, k] })
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span><Link className="font-semibold underline" to={`/fpo/cases/${c.id}`}>{c.caseNo}</Link> · {c.farmerName || 'Farmer'}, {c.village || '—'} · {c.crop} {c.qtyKg} kg reported<Demo on={c.isDemo} />
          {v === 'correction_requested' && <span className="ml-2 rounded-full bg-sun-300 px-2 py-0.5 text-xs font-semibold">Waiting for farmer to correct</span>}
          {c.needsFpoAttention && <span className="ml-2 rounded-full bg-tomato-100 px-2 py-0.5 text-xs font-semibold text-tomato-700">{c.needsFpoAttention}</span>}</span>
        <Btn tone="light" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Close' : 'Check listing'}</Btn>
      </div>
      {open && (
        <form onSubmit={submit} className="mt-3 grid gap-3 rounded-xl bg-stone-50 p-3">
          <ListingFacts c={c} />
          <fieldset className="flex flex-wrap gap-4 text-sm">
            <legend className="mb-1 text-xs font-semibold text-stone-600">Decision</legend>
            {[['approve', 'Approve (weighed and graded)'], ['request_correction', 'Ask the farmer to correct'], ['reject', 'Reject']].map(([k, l]) => (
              <label key={k} className="inline-flex items-center gap-1.5"><input type="radio" name={`d-${c.id}`} checked={f.decision === k} onChange={() => setF({ ...f, decision: k })} />{l}</label>))}
          </fieldset>
          {approve ? <>
            <div className="flex flex-wrap gap-2">
              <Input label="Weighed kg" type="number" min="1" required value={f.weighedKg} onChange={(e) => setF({ ...f, weighedKg: e.target.value })} />
              {GRADES.map((k) => <Input key={k} label={`Grade ${k} %`} type="number" min="0" max="100" required value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />)}
              <Input label="Hours before spoilage (optional)" type="number" min="1" value={f.hoursLeft} onChange={(e) => setF({ ...f, hoursLeft: e.target.value })} />
            </div>
            <Input label="Note" maxLength={300} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="e.g. weighed at farm gate, 10% cracked" />
            {Math.abs(sum - 100) > 0.5 && <p className="text-sm text-tomato-700">Grades add up to {sum}%, not 100%.</p>}
          </> : <>
            <Input label="What is wrong (the farmer reads this)" required minLength={5} maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
            {f.decision === 'request_correction' && <fieldset className="flex flex-wrap gap-3 text-sm">
              <legend className="mb-1 text-xs font-semibold text-stone-600">Details to correct</legend>
              {FIXABLE.map(([k, l]) => <label key={k} className="inline-flex items-center gap-1"><input type="checkbox" checked={f.fields.includes(k)} onChange={() => toggle(k)} />{l}</label>)}
            </fieldset>}
          </>}
          {error?.id === c.id && <p role="alert" className="text-sm text-tomato-700">{error.text}</p>}
          <Btn busy={busy === c.id} disabled={(approve && Math.abs(sum - 100) > 0.5) || (f.decision === 'request_correction' && f.fields.length === 0)}>
            {approve ? 'Save triage' : f.decision === 'reject' ? 'Reject listing' : 'Send back to farmer'}</Btn>
        </form>
      )}
    </li>
  )
}

function LoadRow({ r, now, onDone }) {
  const { busy, error, run } = useAction(onDone)
  const [form, setForm] = useState(null)
  const late = r.confirmBy && Date.parse(r.confirmBy) < now
  return (
    <li className="py-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="font-semibold"><Link className="underline" to={`/fpo/cases/${r.caseId}`}>{r.caseNo}</Link> → {r.buyerName}<Demo on={r.isDemo} /></div>
          <div className="text-stone-600">{r.crop} {r.kg} kg ({kgText(r.plannedKg)}) · farmer {r.farmerName || '—'}, {r.village || '—'}</div>
          <div className="text-xs text-stone-500">
            {r.stage === 'await_confirmation' && <span className={late ? 'text-tomato-700' : ''}>Confirm by {when(r.confirmBy)}{r.buyerPhone ? ` · buyer ${r.buyerPhone}` : ''}</span>}
            {r.vehicleNo && <span>Truck {r.vehicleNo}, driver {r.driverPhone} · </span>}
            {['book_truck', 'weigh_pickup'].includes(r.stage) && <span>Plan assumed truck {paise(r.plannedTransportPaise)} · </span>}
            {r.pickupWeighed && <span>Weighed {kgText(r.pickupWeighed)} · </span>}
            {r.receivedKg && <span>Buyer received {kgText(r.receivedKg)} · </span>}
            {r.disputeWindowEndsAt && <span>Dispute window until {when(r.disputeWindowEndsAt)}</span>}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {r.stage === 'await_confirmation' && <Btn tone="light" onClick={() => setForm('phone')}><Phone size={14} /> Confirmed by phone</Btn>}
          {r.stage === 'book_truck' && <Btn onClick={() => setForm('book')}><Truck size={14} /> Book truck</Btn>}
          {r.stage === 'weigh_pickup' && <Btn onClick={() => setForm('weigh')}><Scale size={14} /> Record pickup weight</Btn>}
          {r.stage === 'await_acknowledgement' && <>
            <Btn tone="green" busy={busy === r.id} onClick={() => run(r.id, `/api/v1/shipments/${r.id}/acknowledge`)}><CheckCircle2 size={14} /> Farmer agrees</Btn>
            <Btn tone="light" onClick={() => setForm('dispute')}>Farmer disputes</Btn>
          </>}
          {r.stage === 'in_transit' && <Btn tone="light" onClick={() => setForm('lost')}>Not delivered</Btn>}
          {r.stage === 'dispute' && <Link to="/fpo/disputes" className="rounded-lg bg-sun-300 px-3 py-1.5 font-semibold">Decide dispute</Link>}
        </div>
      </div>
      {form && <LoadForm kind={form} r={r} busy={busy === r.id} close={() => setForm(null)}
        submit={(path, body) => run(r.id, path, body).then(() => setForm(null))} />}
      {error?.id === r.id && <p role="alert" className="mt-2 text-tomato-700">{error.text}</p>}
    </li>
  )
}

function LoadForm({ kind, r, busy, submit, close }) {
  const [f, setF] = useState({ note: '', vehicleNo: r.vehicleNo || '', driverPhone: r.driverPhone || '+91', trip: '', weighed: { ...r.plannedKg }, reason: 'other' })
  const [photos, setPhotos] = useState([])
  const [upErr, setUpErr] = useState('')
  const addPhoto = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setUpErr('')
    try {
      const fd = new FormData(); fd.append('file', file)
      const up = await api(`/api/v1/shipments/${r.id}/pickup-photos`, { method: 'POST', body: fd })
      setPhotos((p) => [...p, up])
    } catch (err) { setUpErr(err.message) }
  }
  const on = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const go = (e) => {
    e.preventDefault()
    if (kind === 'phone') return submit(`/api/v1/fpo/shipments/${r.id}/confirm-buyer`, { note: f.note })
    if (kind === 'book') {
      const body = { vehicleNo: f.vehicleNo.trim().toUpperCase(), driverPhone: f.driverPhone.replace(/\s/g, '') }
      if (f.trip) body.tripCostPaise = Math.round(Number(f.trip) * 100)
      if (r.quoteId) body.quoteId = r.quoteId
      return submit(`/api/v1/fpo/shipments/${r.id}/book`, body)
    }
    if (kind === 'weigh') return submit(`/api/v1/shipments/${r.id}/status`, { status: 'picked_up', weighedKg: toInts(f.weighed), photos: photos.map((p) => p.key) })
    if (kind === 'dispute') return submit(`/api/v1/shipments/${r.id}/disputes`, { reason: f.reason, note: f.note })
    if (kind === 'lost') return submit(`/api/v1/shipments/${r.id}/disputes`, { reason: 'not_delivered', note: f.note })
  }
  return (
    <form onSubmit={go} className="mt-3 grid gap-3 rounded-xl bg-stone-50 p-3">
      {kind === 'phone' && <Input label="Who confirmed, when, on which number" required minLength={5} maxLength={300} value={f.note} onChange={on('note')} placeholder="Owner Ravi, 10:05, +91 98…" />}
      {kind === 'book' && <div className="flex flex-wrap gap-2">
        <Input label="Vehicle number" required minLength={4} maxLength={20} value={f.vehicleNo} onChange={on('vehicleNo')} placeholder="AP03TX1234" />
        <Input label="Driver phone" required pattern="^\+[1-9]\d{6,14}$" value={f.driverPhone} onChange={on('driverPhone')} />
        <Input label={`Trip cost ₹ (plan assumed ${paise(r.plannedTransportPaise)})`} type="number" min="0" value={f.trip} onChange={on('trip')} />
      </div>}
      {kind === 'book' && <p className="text-xs text-stone-500">If the truck costs more than 5% over the plan, booking is refused: re-plan so the farmer sees the new net first.</p>}
      {kind === 'weigh' && <GradeInputs value={f.weighed} max={r.plannedKg} onChange={(w) => setF({ ...f, weighed: w })} />}
      {kind === 'weigh' && <div className="grid gap-2">
        <label className="grid gap-1 text-xs font-semibold text-stone-600">Weight proof photo (scale reading, loaded crates)
          <input type="file" accept="image/*" capture="environment" onChange={addPhoto} disabled={photos.length >= 6} className="text-sm" />
        </label>
        {photos.length > 0 && <div className="flex gap-2">{photos.map((p) => <img key={p.key} src={p.url} alt="Pickup weight proof" className="h-16 w-16 rounded-lg object-cover" />)}</div>}
        {upErr && <p role="alert" className="text-sm text-tomato-700">{upErr}</p>}
      </div>}
      {kind === 'dispute' && <div className="flex flex-wrap gap-2">
        <label className="grid gap-1 text-xs font-semibold text-stone-600">Reason
          <select value={f.reason} onChange={on('reason')} className="rounded-lg border border-stone-300 px-2 py-1.5 text-sm">
            <option value="short_weight">Short weight</option><option value="grade">Grade</option><option value="damaged">Damaged</option><option value="other">Other</option>
          </select>
        </label>
      </div>}
      {['dispute', 'lost'].includes(kind) && <Input label="What happened (evidence: slip number, photos)" required minLength={3} maxLength={500} value={f.note} onChange={on('note')} />}
      <div className="flex gap-2"><Btn busy={busy}>Save</Btn><Btn type="button" tone="light" onClick={close}>Cancel</Btn></div>
    </form>
  )
}

/* ── Disputes ── */
export function FpoDisputesPage() {
  return <Guard>{() => <Disputes />}</Guard>
}

function Disputes() {
  const { data, error, loading, reload } = useLoad('/api/v1/fpo/disputes')
  const open = (data || []).filter((d) => d.status === 'open')
  const done = (data || []).filter((d) => d.status !== 'open')
  return (
    <Shell title="Disputes">
      {error && <ErrorBox error={error} retry={reload} />}
      {loading && !data && <Skeleton />}
      {data && open.length === 0 && <Card><p className="text-sm text-stone-500">No open disputes.</p></Card>}
      <div className="grid gap-4">{open.map((d) => <DisputeCard key={d.id} d={d} onDone={reload} />)}</div>
      {done.length > 0 && <Card title="Decided" className="mt-6">
        <ul className="space-y-1 text-sm">{done.map((d) => <li key={d.id}>{d.reason.replace('_', ' ')} · accepted {kgText(d.decision?.acceptedKg)} · {d.decision?.note}</li>)}</ul>
      </Card>}
    </Shell>
  )
}

function DisputeCard({ d, onDone }) {
  const [acc, setAcc] = useState({ ...(d.buyerReceivedKg || d.pickupWeighedKg || {}) })
  const [note, setNote] = useState('')
  const { busy, error, run } = useAction(onDone)
  return (
    <Card title={<span>{d.reason.replace('_', ' ')} · raised by {d.raisedByRole} <Link className="text-sm font-normal underline" to={`/fpo/cases/${d.caseId}`}>open case</Link></span>}>
      <dl className="grid grid-cols-2 gap-y-1 text-sm sm:grid-cols-4">
        <dt className="text-stone-500">Weighed at pickup</dt><dd>{kgText(d.pickupWeighedKg)}</dd>
        <dt className="text-stone-500">Buyer says received</dt><dd>{kgText(d.buyerReceivedKg)}</dd>
        <dt className="text-stone-500">Decide by</dt><dd>{when(d.deadline)}</dd>
      </dl>
      <form className="mt-3 grid gap-3" onSubmit={(e) => { e.preventDefault(); run(d.id, `/api/v1/fpo/disputes/${d.id}/decision`, { acceptedKg: toInts(acc), note }) }}>
        <GradeInputs value={acc} max={d.pickupWeighedKg} onChange={setAcc} />
        <Input label="Decision and evidence (weighbridge slip, photos, calls)" required minLength={5} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        <p className="text-xs text-stone-500">Only the accepted kg are settled and owed by the buyer. Only an FPO admin can decide.</p>
        {error && <p role="alert" className="text-sm text-tomato-700">{error.text}</p>}
        <Btn busy={busy === d.id}>Decide and settle</Btn>
      </form>
    </Card>
  )
}

/* ── Payments due + reconciliation ── */
export function FpoMoneyPage() {
  return <Guard>{() => <Money />}</Guard>
}

function Money() {
  const [show, setShow] = useState('open')
  const pays = useLoad(`/api/v1/fpo/payments?status=${show}`)
  const rec = useLoad('/api/v1/fpo/ledger/reconciliation')
  const reload = async () => { await Promise.all([pays.reload(), rec.reload()]) }
  const [ev, setEv] = useState({})
  const { busy, error, run } = useAction(reload)
  const r = rec.data
  return (
    <Shell title="Payments" actions={<div className="flex gap-2">
      <Btn tone="light" onClick={() => setShow(show === 'open' ? 'all' : 'open')}>{show === 'open' ? 'Show paid too' : 'Show open only'}</Btn>
      <Btn tone="light" onClick={reload}>Refresh</Btn></div>}>
      <p className="mb-4 max-w-3xl text-sm text-stone-600">Buyers pay farmers directly. DARE records what is owed; a payment counts as paid only when the farmer, or an FPO admin with evidence, confirms the money arrived.</p>
      {(pays.error || rec.error) && <ErrorBox error={pays.error || rec.error} retry={reload} />}
      {r && <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <Card><div className={`text-2xl font-extrabold ${r.ok ? 'text-leaf-700' : 'text-tomato-700'}`}>{r.ok ? 'Reconciled' : 'Mismatch'}</div><div className="text-sm text-stone-500">{r.journals} journals · debits {paise(r.debitsPaise)} = credits {paise(r.creditsPaise)}</div></Card>
        <Card><div className="text-2xl font-extrabold">{r.overduePayments.length}</div><div className="text-sm text-stone-500">Overdue payments</div></Card>
        <Card><div className="text-2xl font-extrabold">{paise(r.byAccountPaise?.buyer_receivable)}</div><div className="text-sm text-stone-500">Still owed by buyers</div></Card>
      </div>}
      {r && r.paymentMismatches.length > 0 && <div className="mb-4"><ErrorBox error={`${r.paymentMismatches.length} payment(s) disagree with the ledger. Check them before confirming anything else.`} /></div>}
      {pays.loading && !pays.data && <Skeleton />}
      {pays.data && pays.data.length === 0 && <Card><p className="text-sm text-stone-500">No payments open.</p></Card>}
      {pays.data && pays.data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-stone-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-stone-50 text-stone-500"><tr><th className="p-3">Case</th><th>Buyer → farmer</th><th>Amount</th><th>Due</th><th>Status</th><th>Confirm for the farmer</th></tr></thead>
            <tbody>{pays.data.map((p) => (
              <tr key={p.id} className="border-t border-stone-100 align-top">
                <td className="p-3"><Link className="font-semibold underline" to={`/fpo/cases/${p.caseId}`}>{p.caseNo}</Link><Demo on={p.isDemo} /></td>
                <td className="py-3">{p.buyerName} → {p.farmerName || 'farmer'}</td>
                <td className="py-3 font-semibold">{paise(p.amountPaise)}</td>
                <td className={`py-3 ${p.overdue ? 'font-semibold text-tomato-700' : ''}`}>{when(p.dueAt)}{p.overdue ? ' (overdue)' : ''}</td>
                <td className="py-3">{p.status}{p.reference ? ` · ref ${p.reference}` : ''}</td>
                <td className="py-2 pr-3">
                  {p.status === 'paid' ? <Link className="font-semibold underline" to={`/receipt/${p.id}`}>Receipt</Link> :
                  <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(p.id, `/api/v1/fpo/payments/${p.id}/confirm-received`, { evidence: ev[p.id] }) }}>
                    <input aria-label="Evidence" required minLength={5} maxLength={500} placeholder="UPI ref seen on farmer's phone" value={ev[p.id] || ''}
                      onChange={(e) => setEv({ ...ev, [p.id]: e.target.value })} className="w-56 rounded-lg border border-stone-300 px-2 py-1" />
                    <Btn tone="green" busy={busy === p.id}>Received</Btn>
                  </form>}
                  {error?.id === p.id && <p role="alert" className="mt-1 text-tomato-700">{error.text}</p>}
                </td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-xs text-stone-500">Confirming for a farmer needs an FPO admin. Every confirmation is written to the ledger and the audit log.</p>
    </Shell>
  )
}

/* ── Transport quotes ── */
export function FpoQuotesPage() {
  return <Guard>{() => <Quotes />}</Guard>
}

function Quotes() {
  const quotes = useLoad('/api/v1/fpo/transport-quotes')
  const buyers = useLoad('/api/v1/fpo/buyers')
  const verified = (buyers.data || []).filter((b) => b.linkStatus === 'verified')
  const blank = { transporterName: '', vehicleType: 'Tata Ace', capacityKg: 1500, trip: '', stops: [], hours: {}, validHours: 12, maxTrips: 1, source: 'phone' }
  const [f, setF] = useState(blank)
  const { busy, error, run } = useAction(async () => { await quotes.reload(); setF(blank) })
  const withdraw = useAction(quotes.reload)
  const toggle = (id) => setF({ ...f, stops: f.stops.includes(id) ? f.stops.filter((x) => x !== id) : [...f.stops, id] })
  const submit = (e) => {
    e.preventDefault()
    const hours = f.stops.map((id) => Number(f.hours[id] || 0))
    run('new', '/api/v1/fpo/transport-quotes', {
      transporterName: f.transporterName, vehicleType: f.vehicleType, capacityKg: Number(f.capacityKg),
      tripCostPaise: Math.round(Number(f.trip) * 100), stops: f.stops, hoursToStop: hours, maxTrips: Number(f.maxTrips),
      validHours: Number(f.validHours), source: f.source,
    })
  }
  const names = Object.fromEntries((buyers.data || []).map((b) => [b.id, b.businessName]))
  return (
    <Shell title="Transport quotes">
      <p className="mb-4 max-w-3xl text-sm text-stone-600">Record real per-trip prices from transporters. The planner uses a valid quote instead of its per-kg estimate, and one truck can serve several buyers in route order.</p>
      {(quotes.error || buyers.error) && <ErrorBox error={quotes.error || buyers.error} retry={quotes.reload} />}
      <Transporters />
      <Card title="Add a quote" className="mb-4">
        <form onSubmit={submit} className="grid gap-3">
          <div className="flex flex-wrap gap-2">
            <Input label="Transporter" required minLength={2} value={f.transporterName} onChange={(e) => setF({ ...f, transporterName: e.target.value })} />
            <Input label="Vehicle" required minLength={2} value={f.vehicleType} onChange={(e) => setF({ ...f, vehicleType: e.target.value })} />
            <Input label="Capacity kg" type="number" min="1" required value={f.capacityKg} onChange={(e) => setF({ ...f, capacityKg: e.target.value })} />
            <Input label="Trip cost ₹" type="number" min="1" required value={f.trip} onChange={(e) => setF({ ...f, trip: e.target.value })} />
            <Input label="Max trips" type="number" min="1" max="10" required value={f.maxTrips} onChange={(e) => setF({ ...f, maxTrips: e.target.value })} />
            <Input label="Valid for hours" type="number" min="1" max="168" required value={f.validHours} onChange={(e) => setF({ ...f, validHours: e.target.value })} />
            <label className="grid gap-1 text-xs font-semibold text-stone-600">Source
              <select value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} className="rounded-lg border border-stone-300 px-2 py-1.5 text-sm">
                <option value="phone">Phone</option><option value="written">Written</option><option value="rate_card">Rate card</option>
              </select>
            </label>
          </div>
          <fieldset>
            <legend className="text-xs font-semibold text-stone-600">Stops in route order (verified buyers) and hours from the farm to each</legend>
            {verified.length === 0 && <p className="text-sm text-stone-500">Verify a buyer first on the Buyers tab.</p>}
            <div className="mt-2 grid gap-2 sm:grid-cols-2">{verified.map((b) => (
              <div key={b.id} className="flex items-center gap-2 text-sm">
                <input id={`stop-${b.id}`} type="checkbox" checked={f.stops.includes(b.id)} onChange={() => toggle(b.id)} />
                <label htmlFor={`stop-${b.id}`} className="flex-1">{f.stops.includes(b.id) ? `${f.stops.indexOf(b.id) + 1}. ` : ''}{b.businessName}, {b.city}</label>
                {f.stops.includes(b.id) && <input aria-label={`Hours to ${b.businessName}`} type="number" min="0" step="0.25" required className="w-20 rounded-lg border border-stone-300 px-2 py-1"
                  value={f.hours[b.id] ?? ''} onChange={(e) => setF({ ...f, hours: { ...f.hours, [b.id]: e.target.value } })} />}
              </div>))}
            </div>
          </fieldset>
          {error && <p role="alert" className="text-sm text-tomato-700">{error.text}</p>}
          <Btn busy={busy === 'new'} disabled={f.stops.length === 0}>Save quote</Btn>
        </form>
      </Card>
      {quotes.loading && !quotes.data && <Skeleton />}
      {quotes.data && quotes.data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-stone-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-stone-50 text-stone-500"><tr><th className="p-3">Transporter</th><th>Vehicle</th><th>Trip</th><th>Route</th><th>Valid until</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{quotes.data.map((q) => (
              <tr key={q.id} className="border-t border-stone-100">
                <td className="p-3 font-semibold">{q.transporterName}</td><td>{q.vehicleType}, {q.capacityKg} kg</td><td>{paise(q.tripCostPaise)}</td>
                <td>{q.stops.map((s, i) => `${names[s] || 'buyer'} (${q.hoursToStop[i]} h)`).join(' → ')}</td>
                <td>{when(q.validUntil)}</td><td>{q.status}</td>
                <td className="p-3 text-right">{q.status === 'open' && <Btn tone="light" busy={withdraw.busy === q.id} onClick={() => withdraw.run(q.id, `/api/v1/fpo/transport-quotes/${q.id}/withdraw`)}>Withdraw</Btn>}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}
    </Shell>
  )
}

/* ── Farmer membership ── */
export function FpoFarmersPage() {
  return <Guard adminOnly>{(isAdmin) => <Farmers isAdmin={isAdmin} />}</Guard>
}

function Farmers({ isAdmin }) {
  const { data, error, loading, reload } = useLoad('/api/v1/fpo/farmers')
  const { busy, error: actErr, run } = useAction(reload)
  const rows = [...(data || [])].sort((a, b) => (a.membershipStatus === 'pending' ? -1 : 0) - (b.membershipStatus === 'pending' ? -1 : 0))
  return (
    <Shell title="Farmers">
      <p className="mb-4 max-w-3xl text-sm text-stone-600">A farmer who picks your FPO in the app stays pending until an admin approves. In staff-assisted mode, pending farmers cannot get a plan.</p>
      {error && <ErrorBox error={error} retry={reload} />}
      {loading && !data && <Skeleton />}
      {actErr && <div className="mb-3"><ErrorBox error={actErr.text} /></div>}
      {data && data.length === 0 && <Card><p className="text-sm text-stone-500">No farmers yet.</p></Card>}
      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-stone-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-stone-50 text-stone-500"><tr><th className="p-3">Farmer</th><th>Phone</th><th>Village</th><th>Crops</th><th>Membership</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{rows.map((f) => (
              <tr key={f.id} className="border-t border-stone-100">
                <td className="p-3 font-semibold">{f.name || '—'}<Demo on={f.isDemo} /></td><td>{f.phone || '—'}</td><td>{f.village}, {f.district}</td><td>{f.crops.join(', ')}</td>
                <td>{f.membershipStatus}</td>
                <td className="space-x-2 whitespace-nowrap p-3 text-right">{isAdmin && f.membershipStatus !== 'approved' &&
                  <Btn tone="green" busy={busy === f.id} onClick={() => run(f.id, `/api/v1/fpo/farmers/${f.id}/membership`, { action: 'approve' })}>Approve</Btn>}
                {isAdmin && f.membershipStatus === 'pending' &&
                  <Btn tone="light" busy={busy === f.id} onClick={() => run(f.id, `/api/v1/fpo/farmers/${f.id}/membership`, { action: 'reject' })}>Reject</Btn>}
                </td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}
    </Shell>
  )
}


// Transporters who registered in the transporter portal: the FPO admin verifies or suspends them.
function Transporters() {
  const { data, reload } = useLoad('/api/v1/fpo/transporters/registered')
  const { busy, error, run } = useAction(reload)
  const rows = (data || []).filter((t) => t.phone)
  if (!rows.length) return null
  return (
    <Card title="Registered transporters" className="mb-4">
      <table className="w-full text-left text-sm">
        <thead className="text-stone-500"><tr><th className="py-2">Name</th><th>Phone</th><th>Vehicles</th><th>Performance</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{rows.map((t) => (
          <tr key={t.id} className="border-t border-stone-100">
            <td className="py-2 font-semibold">{t.name}</td><td>{t.phone}</td>
            <td>{t.vehicles.map((v) => `${v.vehicleNo} · ${v.vehicleType} · ${v.capacityKg} kg`).join(', ')}</td>
            <td>{t.score?.score == null ? 'New' : `${t.score.score}/100`}</td>
            <td className={t.status === 'verified' ? 'text-leaf-700' : t.status === 'suspended' ? 'text-tomato-700' : ''}>{t.status}</td>
            <td className="space-x-2 whitespace-nowrap py-2 text-right">
              {t.status !== 'verified' && <Btn tone="green" busy={busy === t.id} onClick={() => run(t.id, `/api/v1/fpo/transporters/${t.id}/verify`, { action: 'verify' })}>Verify</Btn>}
              {t.status !== 'suspended' && <Btn tone="light" busy={busy === t.id} onClick={() => run(t.id, `/api/v1/fpo/transporters/${t.id}/verify`, { action: 'suspend' })}>Suspend</Btn>}
            </td>
          </tr>))}</tbody>
      </table>
      {error && <p role="alert" className="mt-2 text-sm text-tomato-700">{error.text}</p>}
      <p className="mt-2 text-xs text-stone-500">Only FPO admins can verify. Verify after checking the RC book, licence and a phone call. Suspending withdraws the transporter's open quotes.</p>
    </Card>
  )
}
