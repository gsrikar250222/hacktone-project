import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, NavLink, Navigate, useParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowLeft, CheckCircle2, RefreshCw, Save, ShieldOff, WifiOff } from 'lucide-react'
import { api, apiEnabled, fmtINR } from '../lib/api'
import { isFpoRole, useAuth } from '../lib/auth'
import { LotCard, ReliabilityBadge } from './Trust'
import { ListingFacts, VerifyLabel } from './Listing'

/* FPO staff screens on the live API: case detail, buyer network, analytics, settings. */

const WhatIfPanel = lazy(() => import('./FpoInsights').then((m) => ({ default: m.WhatIfPanel })))

export function useLoad(path) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const load = useCallback(() => {
    setState((s) => ({ ...s, loading: true }))
    return api(path).then((data) => setState({ data, error: null, loading: false }))
      .catch((e) => setState((s) => ({ ...s, error: e.status === 0 ? 'You are offline.' : e.message, loading: false })))
  }, [path])
  useEffect(() => { load() }, [load])
  return { ...state, reload: load }
}

export function Guard({ children, adminOnly = false }) {
  const { user, ready } = useAuth()
  if (!apiEnabled) return <Shell title="Live FPO tools"><p className="text-stone-600">This site is the public demo and is not connected to the live platform. <Link className="underline" to="/dashboard">See the demo dashboard</Link>.</p></Shell>
  if (!ready) return <Shell title=""><Skeleton /></Shell>
  if (!user) return <Navigate to="/login" replace />
  if (!isFpoRole(user)) return <Shell title="Not available"><p>This page is for FPO staff.</p></Shell>
  if (adminOnly && !['fpo_admin', 'super_admin'].includes(user.role)) return children(false)
  return children(true)
}

export function Shell({ title, children, actions }) {
  const { user } = useAuth()
  const tab = ({ isActive }) => `rounded-full px-3 py-1.5 text-sm font-semibold ${isActive ? 'bg-soil-900 text-white' : 'bg-white text-stone-600 hover:text-soil-900'}`
  return (
    <section className="mx-auto max-w-7xl px-6 pb-24 pt-28">
      <nav aria-label="FPO" className="flex flex-wrap gap-2">
        <NavLink to="/dashboard" end className={tab}>Overview</NavLink>
        <NavLink to="/fpo/ops" className={tab}>Today</NavLink>
        <NavLink to="/map" className={tab}>Map</NavLink>
        <NavLink to="/fpo/disputes" className={tab}>Disputes</NavLink>
        <NavLink to="/fpo/money" className={tab}>Payments</NavLink>
        <NavLink to="/fpo/quotes" className={tab}>Transport</NavLink>
        <NavLink to="/fpo/farmers" className={tab}>Farmers</NavLink>
        <NavLink to="/fpo/buyers" className={tab}>Buyers</NavLink>
        <NavLink to="/fpo/analytics" className={tab}>Analytics</NavLink>
        <NavLink to="/fpo/finance" className={tab}>Finance</NavLink>
        <NavLink to="/fpo/harvests" className={tab}>Harvests</NavLink>
        <NavLink to="/fpo/performance" className={tab}>Performance</NavLink>
        <NavLink to="/fpo/alerts" className={tab}>Alerts</NavLink>
        <NavLink to="/fpo/settings" className={tab}>Settings</NavLink>
        {user?.role === 'super_admin' && <NavLink to="/admin" className={tab}>DARE admin</NavLink>}
      </nav>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-extrabold text-soil-900">{title}</h1>
        {actions}
      </div>
      <div className="mt-6">{children}</div>
    </section>
  )
}

export const Skeleton = () => <div className="grid gap-4" role="status" aria-label="Loading">{[0, 1, 2].map((i) => <div key={i} className="h-24 animate-pulse rounded-2xl bg-stone-200" />)}</div>

export function ErrorBox({ error, retry }) {
  return (
    <div role="alert" className="flex items-center gap-3 rounded-2xl border border-tomato-200 bg-tomato-50 p-4 text-tomato-800">
      <WifiOff size={18} /> <span className="flex-1">{error}</span>
      {retry && <button onClick={retry} className="inline-flex items-center gap-1 rounded-lg bg-white px-3 py-1.5 text-sm font-semibold"><RefreshCw size={14} /> Retry</button>}
    </div>
  )
}

export const Card = ({ title, children, className = '' }) => (
  <div className={`rounded-2xl border border-stone-200 bg-white p-5 shadow-sm ${className}`}>
    {title && <h2 className="mb-3 text-lg font-bold text-soil-900">{title}</h2>}
    {children}
  </div>
)

/* ── Case detail: every plan version, its inputs, deliveries ── */
export function FpoCasePage() {
  const { id } = useParams()
  return <Guard>{() => <CaseDetail id={id} />}</Guard>
}

function CaseDetail({ id }) {
  const { data, error, loading, reload } = useLoad(`/api/v1/cases/${id}`)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  if (loading && !data) return <Shell title="Case"><Skeleton /></Shell>
  if (error && !data) return <Shell title="Case"><ErrorBox error={error} retry={reload} /></Shell>
  const { case: c, plans, shipments, payments } = data
  const replan = async () => {
    setBusy(true); setMsg('')
    try { await api(`/api/v1/cases/${id}/plan`, { method: 'POST' }); await reload() } catch (e) { setMsg(e.message) } finally { setBusy(false) }
  }
  return (
    <Shell title={`${c.caseNo} · ${c.crop} ${c.qtyKg.toLocaleString('en-IN')} kg`}
      actions={<div className="flex gap-2">
        <Link to="/dashboard" className="inline-flex items-center gap-1 rounded-xl bg-white px-3 py-2 text-sm font-semibold shadow-sm"><ArrowLeft size={14} /> Back</Link>
        {!['in_transit', 'rescued', 'cancelled'].includes(c.status) && <button onClick={replan} disabled={busy} className="inline-flex items-center gap-1 rounded-xl bg-soil-900 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"><RefreshCw size={14} /> Re-plan now</button>}
      </div>}>
      {msg && <div className="mb-4"><ErrorBox error={msg} /></div>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Farmer report">
          <dl className="grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-stone-500">Farmer</dt><dd>{c.farmerName || '—'} · {c.village || '—'}</dd>
            <dt className="text-stone-500">Status</dt><dd className="font-semibold">{c.status}</dd>
            {c.verification && <><dt className="text-stone-500">FPO check</dt><dd><VerifyLabel v={c.verification} /></dd></>}
            <dt className="text-stone-500">Spoils by</dt><dd>{c.spoilageDeadline ? new Date(c.spoilageDeadline).toLocaleString('en-IN') : '—'}</dd>
            <dt className="text-stone-500">Mandi baseline</dt><dd>{c.baselinePricePerKg != null ? `₹${c.baselinePricePerKg}/kg` : 'No stored price'}</dd>
          </dl>
          {c.baselineSource && <p className="mt-2 text-xs text-stone-500">From {c.baselineSource.market} modal price ₹{c.baselineSource.modalPricePerQuintal}/quintal on {c.baselineSource.date?.slice(0, 10)} ({c.baselineSource.source}), minus ₹{c.baselineSource.deductionPerKg}/kg.</p>}
          {c.transcript && <blockquote className="mt-3 rounded-xl bg-stone-50 p-3 text-sm">“{c.transcript}”{c.transcriptSource && <span className="mt-1 block text-xs text-stone-500">Speech-to-text: {c.transcriptSource.provider}{c.transcriptSource.editedByFarmer ? ', edited by farmer' : ''}</span>}</blockquote>}
          {c.voiceNoteUrl && <audio className="mt-3 w-full" controls src={c.voiceNoteUrl} />}
          <div className="mt-3"><ListingFacts c={c} /></div>
        </Card>
        <Card title="Quality">
          {c.aiGrade ? <>
            <div className="flex h-4 overflow-hidden rounded-full" aria-label={`Grade A ${c.aiGrade.A}%, B ${c.aiGrade.B}%, C ${c.aiGrade.C}%`}>
              <span className="bg-leaf-500" style={{ width: `${c.aiGrade.A}%` }} /><span className="bg-sun-400" style={{ width: `${c.aiGrade.B}%` }} /><span className="bg-tomato-400" style={{ width: `${c.aiGrade.C}%` }} />
            </div>
            <p className="mt-2 text-sm">A {c.aiGrade.A}% · B {c.aiGrade.B}% · C {c.aiGrade.C}%</p>
            <p className="mt-1 text-xs text-stone-500">{c.aiGrade.model === 'farmer_manual' ? 'Set by the farmer' : `${c.aiGrade.model}, ${Math.round(c.aiGrade.confidence * 100)}% sure`}{c.aiGrade.correctedByFarmer && c.aiGrade.suggested ? ` · farmer corrected the suggestion (A ${c.aiGrade.suggested.A}%)` : ''}</p>
            {c.aiGrade.notes && <p className="mt-1 text-sm">{c.aiGrade.notes}</p>}
          </> : <p className="text-sm text-stone-500">No grade yet.</p>}
          {c.photos.length > 0 && <div className="mt-3 grid grid-cols-3 gap-2">{c.photos.map((u, i) => <img key={i} src={u} alt={`Lot photo ${i + 1}`} className="aspect-square rounded-lg object-cover" />)}</div>}
        </Card>
        <Card title="Deliveries">
          {shipments.length === 0 ? <p className="text-sm text-stone-500">No plan accepted yet.</p> : (
            <ul className="space-y-2 text-sm">{shipments.map((s) => {
              const pay = payments.find((p) => p.shipmentId === s.id)
              return <li key={s.id} className="flex justify-between gap-2"><span>{s.buyerName} · {s.kg} kg</span><span className="font-semibold">{s.status}{pay ? ` · ${pay.status}` : ''}</span></li>
            })}</ul>)}
        </Card>
      </div>
      {!['in_transit', 'rescued', 'cancelled', 'expired'].includes(c.status) && c.aiGrade &&
        <div className="mt-6"><Suspense fallback={<Skeleton />}><WhatIfPanel caseId={id} /></Suspense></div>}
      <h2 className="mt-10 text-xl font-bold text-soil-900">Plan versions</h2>
      {plans.length === 0 && <p className="mt-2 text-sm text-stone-500">No plan yet.</p>}
      <div className="mt-4 space-y-4">
        {plans.map((p) => <PlanCard key={p.id} p={p} caseId={id}
          canCounter={p.id === c.activePlanId && ['searching', 'plan_ready', 'no_feasible_plan'].includes(c.status)} />)}
      </div>
      <div className="mt-4"><LotCard caseId={id} /></div>
    </Shell>
  )
}

function PlanCard({ p, caseId, canCounter }) {
  const [open, setOpen] = useState(false)
  const [asking, setAsking] = useState(null)
  const snap = p.inputsSnapshot || {}
  const priceOf = (offerId) => (snap.offers || []).find((o) => o.offerId === offerId)?.pricesPerKg || {}
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-bold">v{p.version} · {p.trigger} · <span className={p.status === 'accepted' ? 'text-leaf-700' : p.status === 'superseded' ? 'text-stone-400' : ''}>{p.status}</span></div>
        <div className="text-sm">{p.feasible ? <>Net <b>{fmtINR(p.net)}</b> vs mandi {fmtINR(p.baseline)} ({p.extra >= 0 ? '+' : ''}{fmtINR(p.extra)})</> : <b className="text-tomato-700">No feasible recovery plan</b>}</div>
      </div>
      <table className="mt-3 w-full text-left text-sm">
        <thead className="text-stone-500"><tr><th>Buyer</th><th>kg</th><th>km</th><th>Gross</th><th>Costs</th><th>Net</th>{canCounter && <th />}</tr></thead>
        <tbody>{p.lines.map((l) => <tr key={l.offerId} className="border-t border-stone-100"><td>{l.buyerName}</td><td>{l.kg}</td><td>{l.km}</td><td>{fmtINR(l.gross)}</td><td>{fmtINR(l.costs)}</td><td className="font-semibold">{fmtINR(l.net)}</td>
          {canCounter && <td>{l.offerId && <button onClick={() => setAsking(asking === l.offerId ? null : l.offerId)} className="text-xs font-semibold text-leaf-700 underline">Ask a better price</button>}</td>}</tr>)}</tbody>
      </table>
      {asking && <CounterForm offerId={asking} caseId={caseId} prices={priceOf(asking)} close={() => setAsking(null)} />}
      {p.rejected.length > 0 && <p className="mt-2 text-xs text-stone-500">Not picked: {p.rejected.map((r) => `${r.buyerName} (${r.reason})`).join('; ')}</p>}
      <button onClick={() => setOpen(!open)} className="mt-3 text-sm font-semibold text-leaf-700 underline" aria-expanded={open}>{open ? 'Hide' : 'Show'} inputs behind these numbers</button>
      {open && <div className="mt-2 space-y-1 text-xs text-stone-600">
        <p>Computed {snap.computedAt?.replace('T', ' ').slice(0, 19)} UTC with {p.solver}. Distances: {snap.distanceMethod}.</p>
        <p>Costs: handling ₹{snap.costSettings?.handlingPerKg}/kg, transport ₹{snap.costSettings?.transportBase} + ₹{snap.costSettings?.transportPerKm}/kg/km.</p>
        <ul className="list-disc pl-5">{(snap.offers || []).map((o) => <li key={o.offerId}>{o.buyerName}: {Object.entries(o.pricesPerKg).map(([g, v]) => `${g} ₹${v}`).join(', ')}; {o.remainingKg} kg free{o.heldByThisCaseKg ? ` (+${o.heldByThisCaseKg} held for this case)` : ''}; offer valid until {o.validUntil?.slice(0, 10)}</li>)}</ul>
      </div>}
    </Card>
  )
}

function CounterForm({ offerId, caseId, prices, close }) {
  const grades = ['A', 'B', 'C'].filter((g) => prices[g] != null)
  const [ask, setAsk] = useState(Object.fromEntries(grades.map((g) => [g, prices[g]])))
  const [note, setNote] = useState('')
  const [state, setState] = useState({ busy: false, msg: '', sent: false })
  const send = async (e) => {
    e.preventDefault()
    setState({ busy: true, msg: '', sent: false })
    try {
      const pricesPerKg = Object.fromEntries(grades.map((g) => [g, Number(ask[g])]))
      await api(`/api/v1/offers/${offerId}/counter`, { method: 'POST', body: { caseId, pricesPerKg, note: note || null } })
      setState({ busy: false, msg: '', sent: true })
    } catch (err) { setState({ busy: false, msg: err.message, sent: false }) }
  }
  if (state.sent) return <p role="status" className="mt-3 rounded-xl bg-leaf-50 p-3 text-sm text-leaf-800">Sent to the buyer. If they accept, DARE re-plans and the farmer approves the new plan as usual.</p>
  return (
    <form onSubmit={send} className="mt-3 grid gap-2 rounded-xl bg-stone-50 p-3 text-sm">
      <p className="font-semibold">Ask this buyer for more (₹/kg). A counter can only ask above the current price.</p>
      <div className="flex flex-wrap gap-2">{grades.map((g) => (
        <label key={g} className="grid gap-1 text-xs font-semibold text-stone-600">Grade {g} (now ₹{prices[g]})
          <input type="number" step="0.5" min={prices[g]} required value={ask[g]} onChange={(e) => setAsk({ ...ask, [g]: e.target.value })} className="w-28 rounded-lg border border-stone-300 px-2 py-1.5 text-sm" />
        </label>))}</div>
      <label className="grid gap-1 text-xs font-semibold text-stone-600">Note to the buyer
        <input maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} className="rounded-lg border border-stone-300 px-2 py-1.5 text-sm" placeholder="Firm, freshly picked, sorted" />
      </label>
      {state.msg && <p role="alert" className="text-tomato-700">{state.msg}</p>}
      <div className="flex gap-2">
        <button disabled={state.busy} className="rounded-lg bg-soil-900 px-3 py-1.5 font-semibold text-white disabled:opacity-50">Send counter-offer</button>
        <button type="button" onClick={close} className="rounded-lg bg-white px-3 py-1.5 font-semibold shadow-sm">Cancel</button>
      </div>
    </form>
  )
}

/* ── Buyer network ── */
export function FpoBuyersPage() {
  return <Guard adminOnly>{(isAdmin) => <Buyers isAdmin={isAdmin} />}</Guard>
}

function Buyers({ isAdmin }) {
  const { data, error, loading, reload } = useLoad('/api/v1/fpo/buyers')
  const [busy, setBusy] = useState(null)
  const act = async (id, action) => {
    setBusy(id)
    try { await api(`/api/v1/fpo/buyers/${id}`, { method: 'POST', body: { action } }); await reload() } finally { setBusy(null) }
  }
  return (
    <Shell title="Buyer network">
      {error && <ErrorBox error={error} retry={reload} />}
      {loading && !data && <Skeleton />}
      {data && data.length === 0 && <Card><p>No buyers have joined yet. Buyers sign up in the mobile app; you verify them here.</p></Card>}
      {data && data.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-stone-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-stone-50 text-stone-500"><tr><th className="p-3">Business</th><th>Type</th><th>City</th><th>Open offers</th><th>Reliability</th><th>Status</th>{isAdmin && <th><span className="sr-only">Actions</span></th>}</tr></thead>
            <tbody>
              {data.map((b) => (
                <tr key={b.id} className="border-t border-stone-100">
                  <td className="p-3 font-semibold">{b.businessName}{b.isDemo && <span className="ml-2 rounded bg-stone-100 px-1.5 text-xs text-stone-500">demo</span>}</td>
                  <td>{b.type}</td><td>{b.city}</td>
                  <td>{b.openOffers.map((o) => `${o.crop} ${o.remainingKg}/${o.capacityKg} kg`).join(', ') || '—'}</td>
                  <td><ReliabilityBadge buyerId={b.id} /></td>
                  <td>{b.status === 'suspended' ? <span className="text-tomato-700">Suspended</span> : b.verified ? <span className="inline-flex items-center gap-1 text-leaf-700"><CheckCircle2 size={14} /> Verified</span> : 'Pending'}</td>
                  {isAdmin && <td className="space-x-2 whitespace-nowrap p-3 text-right">
                    {!b.verified && b.status !== 'suspended' && <button disabled={busy === b.id} onClick={() => act(b.id, 'verify')} className="rounded-lg bg-leaf-600 px-3 py-1.5 font-semibold text-white">Verify</button>}
                    {b.status !== 'suspended'
                      ? <button disabled={busy === b.id} onClick={() => act(b.id, 'suspend')} className="inline-flex items-center gap-1 rounded-lg bg-stone-100 px-3 py-1.5 font-semibold"><ShieldOff size={14} /> Suspend</button>
                      : <button disabled={busy === b.id} onClick={() => act(b.id, 'reinstate')} className="rounded-lg bg-stone-100 px-3 py-1.5 font-semibold">Reinstate</button>}
                  </td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Shell>
  )
}

/* ── Analytics (from real cases only) ── */
export function FpoAnalyticsPage() {
  return <Guard>{() => <Analytics />}</Guard>
}

function Analytics() {
  const { data, error, loading, reload } = useLoad('/api/v1/fpo/cases?limit=200')
  const stats = useMemo(() => {
    if (!data) return null
    const rescued = data.items.filter((c) => ['accepted', 'in_transit', 'rescued'].includes(c.status) && c.activePlan)
    const by = (key) => Object.values(data.items.reduce((m, c) => {
      const k = c[key]; m[k] = m[k] || { name: k, cases: 0 }; m[k].cases += 1; return m
    }, {}))
    return {
      total: data.total, rescued: rescued.length,
      net: rescued.reduce((s, c) => s + c.activePlan.net, 0), extra: rescued.reduce((s, c) => s + c.activePlan.extra, 0),
      byReason: by('reason'), byCrop: by('crop'),
    }
  }, [data])
  return (
    <Shell title="Analytics">
      {error && <ErrorBox error={error} retry={reload} />}
      {loading && !data && <Skeleton />}
      {stats && stats.total === 0 && <Card><p>No cases yet. Charts appear after the first farmer report.</p></Card>}
      {stats && stats.total > 0 && <>
        <div className="grid gap-4 sm:grid-cols-4">
          {[['Cases', stats.total], ['Rescued or moving', stats.rescued], ['Net to farmers', fmtINR(stats.net)], ['Above mandi', fmtINR(stats.extra)]].map(([l, v]) =>
            <Card key={l}><div className="text-2xl font-extrabold">{v}</div><div className="text-sm text-stone-500">{l}</div></Card>)}
        </div>
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          {[['Why sales failed', stats.byReason], ['Crops', stats.byCrop]].map(([t, rows]) => (
            <Card key={t} title={t}>
              <div className="h-64"><ResponsiveContainer><BarChart data={rows}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="name" fontSize={12} /><YAxis allowDecimals={false} fontSize={12} /><Tooltip /><Bar dataKey="cases" fill="#2a9853" radius={[6, 6, 0, 0]} /></BarChart></ResponsiveContainer></div>
            </Card>))}
        </div>
        <p className="mt-3 text-xs text-stone-500">Based on the latest {data.items.length} of {data.total} cases. Demo records are included only if your FPO is the demo FPO.</p>
      </>}
    </Shell>
  )
}

/* ── Settings: cost parameters every plan uses ── */
const FIELDS = [
  ['handlingPerKg', 'Handling (₹/kg)'], ['transportBase', 'Transport base (₹/kg)'], ['transportPerKm', 'Transport per km (₹/kg/km)'],
  ['avgSpeedKmh', 'Average truck speed (km/h)'], ['roadFactor', 'Road factor (straight line → road)'],
  ['vehicleCapacityKg', 'Truck capacity (kg)'], ['truckFixedCost', 'Fixed cost per truck (₹)'],
  ['baselineMarket', 'Baseline mandi'], ['baselineDeductionPerKg', 'Mandi commission + unloading (₹/kg)'],
]

export function FpoSettingsPage() {
  return <Guard adminOnly>{(isAdmin) => <Settings isAdmin={isAdmin} />}</Guard>
}

function Settings({ isAdmin }) {
  const { data, error, loading, reload } = useLoad('/api/v1/fpo/settings')
  const [form, setForm] = useState(null)
  const [msg, setMsg] = useState(null)
  useEffect(() => { if (data) setForm(data.settings) }, [data])
  const save = async (e) => {
    e.preventDefault(); setMsg(null)
    const body = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, k === 'baselineMarket' ? v : Number(v)]))
    try { await api('/api/v1/fpo/settings', { method: 'PUT', body }); setMsg({ ok: true, text: 'Saved. New plans use these numbers.' }); reload() } catch (err) { setMsg({ ok: false, text: err.message }) }
  }
  return (
    <Shell title={data ? `Settings · ${data.name}` : 'Settings'}>
      {error && <ErrorBox error={error} retry={reload} />}
      {loading && !form && <Skeleton />}
      {form && (
        <form onSubmit={save} className="grid max-w-2xl gap-4 rounded-2xl border border-stone-200 bg-white p-6">
          {FIELDS.map(([k, label]) => (
            <label key={k} className="grid gap-1 text-sm font-semibold text-soil-900">{label}
              <input disabled={!isAdmin} required value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                inputMode={k === 'baselineMarket' ? 'text' : 'decimal'} type={k === 'baselineMarket' ? 'text' : 'number'} step="any" min="0"
                className="rounded-xl border border-stone-300 px-3 py-2 font-normal disabled:bg-stone-50" />
            </label>))}
          {!isAdmin && <p className="text-sm text-stone-500">Only an FPO admin can change these.</p>}
          {msg && <p role="status" className={msg.ok ? 'text-leaf-700' : 'text-tomato-700'}>{msg.text}</p>}
          {isAdmin && <button className="inline-flex w-fit items-center gap-2 rounded-xl bg-soil-900 px-4 py-2 font-semibold text-white"><Save size={16} /> Save</button>}
        </form>
      )}
    </Shell>
  )
}
