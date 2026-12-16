import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { AlertTriangle, CheckCircle2, Download, FlaskConical, ScanSearch } from 'lucide-react'
import { API_URL, api, auth } from '../lib/api'
import { perKg, rupees } from '../lib/money'
import { Card, ErrorBox, Guard, Shell, Skeleton, useLoad } from './Fpo'

/* FPO insight screens on the live API: what-if (on the case page), finance, harvest calendar,
   farmer performance and anomaly review. Actual money and estimates are always shown apart. */

const isoDay = (d) => d.toISOString().slice(0, 10)
const addDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return isoDay(d) }

function Empty({ children }) {
  return <p className="rounded-2xl border border-dashed border-stone-300 bg-white p-6 text-center text-sm text-stone-500">{children}</p>
}

const Pill = ({ tone = 'stone', children }) => {
  const c = { stone: 'bg-stone-100 text-stone-700', leaf: 'bg-leaf-100 text-leaf-800', sun: 'bg-sun-100 text-sun-800', tomato: 'bg-tomato-100 text-tomato-800' }[tone]
  return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${c}`}>{children}</span>
}

/* ── 1. What-if (rendered inside the FPO case page) ── */
export function WhatIfPanel({ caseId }) {
  const [state, setState] = useState({ busy: false, data: null, error: '' })
  const [wait, setWait] = useState('')
  const [floor, setFloor] = useState('')
  const [split, setSplit] = useState({ A: '', B: '', C: '' })
  const run = async (e) => {
    e?.preventDefault()
    const sc = {}
    if (wait) sc.waitHours = Number(wait)
    if (floor) sc.minPricePerKg = Number(floor)
    if (split.A !== '' || split.B !== '' || split.C !== '') sc.gradeSplit = { A: Number(split.A || 0), B: Number(split.B || 0), C: Number(split.C || 0) }
    setState({ busy: true, data: state.data, error: '' })
    try {
      const data = await api(`/api/v1/cases/${caseId}/what-if`, { method: 'POST', body: { scenarios: Object.keys(sc).length ? [{ label: 'Your scenario', ...sc }] : [] } })
      setState({ busy: false, data, error: '' })
    } catch (err) { setState({ busy: false, data: state.data, error: err.message }) }
  }
  return (
    <Card title="What if?">
      <p className="text-sm text-stone-600">Re-run DARE on this lot's real offers with a change. Nothing is saved or sent to buyers.</p>
      <form onSubmit={run} className="mt-3 flex flex-wrap items-end gap-3 text-sm">
        <label className="grid gap-1 text-xs font-semibold text-stone-600">Wait (hours)<input type="number" min="0" max="72" value={wait} onChange={(e) => setWait(e.target.value)} className="w-24 rounded-lg border border-stone-300 px-2 py-1.5" /></label>
        <label className="grid gap-1 text-xs font-semibold text-stone-600">Price floor (₹/kg)<input type="number" min="0" step="0.5" value={floor} onChange={(e) => setFloor(e.target.value)} className="w-28 rounded-lg border border-stone-300 px-2 py-1.5" /></label>
        {['A', 'B', 'C'].map((g) => <label key={g} className="grid gap-1 text-xs font-semibold text-stone-600">Grade {g} %<input type="number" min="0" max="100" value={split[g]} onChange={(e) => setSplit({ ...split, [g]: e.target.value })} className="w-20 rounded-lg border border-stone-300 px-2 py-1.5" /></label>)}
        <button disabled={state.busy} className="inline-flex items-center gap-1 rounded-xl bg-soil-900 px-3 py-2 font-semibold text-white disabled:opacity-50"><FlaskConical size={14} /> {state.busy ? 'Simulating…' : 'Simulate'}</button>
      </form>
      {state.error && <div className="mt-3"><ErrorBox error={state.error} /></div>}
      {state.busy && !state.data && <div className="mt-3"><Skeleton /></div>}
      {state.data && <WhatIfResults data={state.data} />}
    </Card>
  )
}

export function WhatIfResults({ data }) {
  const cur = data.current
  return (
    <div className="mt-4" aria-live="polite">
      <p className="rounded-xl bg-sun-50 p-3 text-xs text-sun-900">{data.disclaimer}</p>
      <table className="mt-3 w-full text-left text-sm">
        <thead className="text-stone-500"><tr><th>Scenario</th><th>Sold kg</th><th>Mandi kg</th><th>Farmer net</th><th>Change</th></tr></thead>
        <tbody>
          <tr className="border-t border-stone-100 font-semibold"><td>Today (current offers)</td><td>{cur.soldKg}</td><td>{cur.mandiKg}</td><td>{rupees(cur.netPaise)}</td><td>—</td></tr>
          {data.scenarios.map((s) => (
            <tr key={s.id} className="border-t border-stone-100 align-top">
              <td><div className="font-semibold">{s.label}{data.bestScenarioId === s.id && <> <Pill tone="leaf">best</Pill></>}</div>
                <ul className="mt-1 list-disc pl-4 text-xs text-stone-500">{[...s.why, ...s.notes].map((w, i) => <li key={i}>{w}</li>)}</ul></td>
              <td>{s.result.soldKg}</td><td>{s.result.mandiKg}</td><td>{s.result.netPaise == null ? 'Not shown' : rupees(s.result.netPaise)}</td>
              <td className={s.verdict === 'better' ? 'text-leaf-700' : s.verdict === 'worse' ? 'text-tomato-700' : ''}>{s.deltaNetPaise == null ? '—' : `${s.deltaNetPaise >= 0 ? '+' : '−'}${rupees(Math.abs(s.deltaNetPaise))}`}</td>
            </tr>))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-stone-500">{data.offersConsidered} real offers considered · solver {data.solver} · mandi baseline ₹{data.baselinePricePerKg}/kg (today's, not forecast).</p>
    </div>
  )
}

/* ── 5. Finance ── */
export function FpoFinancePage() {
  return <Guard>{(isAdmin) => <Finance isAdmin={isAdmin} />}</Guard>
}

function Finance({ isAdmin }) {
  const [range, setRange] = useState({ from: '', to: '' })
  const q = new URLSearchParams(Object.entries(range).filter(([, v]) => v)).toString()
  const { data, error, loading, reload } = useLoad(`/api/v1/fpo/finance/summary${q ? `?${q}` : ''}`)
  const download = async () => {
    const res = await fetch(`${API_URL}/api/v1/fpo/finance/export.csv${q ? `?${q}` : ''}`, { headers: { Authorization: `Bearer ${auth.token()}` }, credentials: 'include' })
    const url = URL.createObjectURL(await res.blob())
    const a = Object.assign(document.createElement('a'), { href: url, download: 'fpo-ledger.csv' }); a.click(); URL.revokeObjectURL(url)
  }
  return (
    <Shell title="Finance" actions={<div className="flex flex-wrap items-end gap-2 text-sm">
      <label className="grid text-xs font-semibold text-stone-600">From<input type="date" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} className="rounded-lg border border-stone-300 px-2 py-1" /></label>
      <label className="grid text-xs font-semibold text-stone-600">To<input type="date" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} className="rounded-lg border border-stone-300 px-2 py-1" /></label>
      {isAdmin && <button onClick={download} className="inline-flex items-center gap-1 rounded-xl bg-white px-3 py-2 font-semibold shadow-sm"><Download size={14} /> Ledger CSV</button>}
    </div>}>
      {error && <div className="mb-4"><ErrorBox error={error} retry={reload} /></div>}
      {loading && !data ? <Skeleton /> : data && <FinanceView d={data} />}
    </Shell>
  )
}

export function FinanceView({ d }) {
  const a = d.actual
  const tiles = [['Sales (settled)', rupees(a.salesGrossPaise)], ['Farmers earned', rupees(a.farmerNetPaise)], ['Received', rupees(a.receivedPaise)],
    ['Still owed', rupees(d.receivables.outstandingPaise)], ['Extra vs mandi', rupees(a.farmerExtraVsMandiPaise)], ['Avg price', perKg(a.avgPricePerKgPaise)]]
  const aging = [['Not due', 'not_due'], ['1–7 days', '1_7'], ['8–30 days', '8_30'], ['30+ days', 'over_30']]
  return (
    <div className="grid gap-4">
      <p className="text-sm text-stone-600"><b>{a.label}.</b> {a.settledLoads} settled loads, {a.kgSold.toLocaleString('en-IN')} kg.</p>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">{tiles.map(([k, v]) => (
        <div key={k} className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm"><div className="text-xs text-stone-500">{k}</div><div className="mt-1 text-xl font-extrabold text-soil-900">{v}</div></div>))}</div>
      <div className="rounded-2xl border border-dashed border-sun-300 bg-sun-50 p-4 text-sm"><b>{d.estimate.label}:</b> {rupees(d.estimate.netPaise)} on {d.estimate.loads} loads ({d.estimate.kg.toLocaleString('en-IN')} kg).</div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Monthly (actual)">
          {d.monthly.length === 0 ? <Empty>No settled sales in this period.</Empty> : <div className="h-64"><ResponsiveContainer>
            <BarChart data={d.monthly.map((m) => ({ month: m.month, Sales: m.grossPaise / 100, 'Farmer net': m.farmerNetPaise / 100, Received: m.receivedPaise / 100 }))}>
              <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="month" /><YAxis /><Tooltip formatter={(v) => '₹' + Math.round(v).toLocaleString('en-IN')} /><Legend />
              <Bar dataKey="Sales" fill="#6b8f3a" /><Bar dataKey="Farmer net" fill="#2f5d1e" /><Bar dataKey="Received" fill="#e0a526" />
            </BarChart></ResponsiveContainer></div>}
        </Card>
        <Card title="Money owed by buyers (aging)">
          <table className="w-full text-sm"><tbody>{aging.map(([label, k]) => <tr key={k} className="border-t border-stone-100"><td className="py-1">{label}</td><td>{d.receivables.aging[k].count}</td><td className="text-right font-semibold">{rupees(d.receivables.aging[k].amountPaise)}</td></tr>)}</tbody></table>
          {d.receivables.overdue.length > 0 && <><h3 className="mt-4 text-sm font-bold">Overdue</h3><ul className="mt-1 space-y-1 text-sm">{d.receivables.overdue.map((r) => <li key={r.paymentId} className="flex justify-between"><span>{r.buyerName} · {r.daysOverdue} days</span><b className="text-tomato-700">{rupees(r.amountPaise)}</b></li>)}</ul></>}
        </Card>
        <Card title="By crop">{d.byCrop.length === 0 ? <Empty>No sales yet.</Empty> : <table className="w-full text-sm"><thead className="text-stone-500"><tr><th className="text-left">Crop</th><th>kg</th><th className="text-right">Sales</th><th className="text-right">Farmers</th></tr></thead><tbody>{d.byCrop.map((c) => <tr key={c.crop} className="border-t border-stone-100"><td>{c.crop}</td><td className="text-center">{c.kg.toLocaleString('en-IN')}</td><td className="text-right">{rupees(c.grossPaise)}</td><td className="text-right">{rupees(c.farmerNetPaise)}</td></tr>)}</tbody></table>}</Card>
        <Card title="By buyer">{d.byBuyer.length === 0 ? <Empty>No buyers with settled loads.</Empty> : <table className="w-full text-sm"><thead className="text-stone-500"><tr><th className="text-left">Buyer</th><th>Loads</th><th className="text-right">Sales</th><th className="text-right">Owed</th><th className="text-right">Days to pay</th></tr></thead><tbody>{d.byBuyer.map((b) => <tr key={b.buyerId} className="border-t border-stone-100"><td>{b.buyerName}</td><td className="text-center">{b.loads}</td><td className="text-right">{rupees(b.grossPaise)}</td><td className="text-right">{rupees(b.outstandingPaise)}</td><td className="text-right">{b.avgDaysToPay ?? '—'}</td></tr>)}</tbody></table>}</Card>
      </div>
      <p className={`flex items-center gap-2 text-sm ${d.reconciliation.ok ? 'text-leaf-700' : 'text-tomato-700'}`}>{d.reconciliation.ok ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />} Ledger {d.reconciliation.ok ? 'reconciles' : 'does not reconcile'}: {d.reconciliation.journals} journals, {d.reconciliation.paymentMismatches} payment mismatches. <Link to="/fpo/money" className="underline">Payments</Link></p>
    </div>
  )
}

/* ── 3. Harvest calendar ── */
export function FpoHarvestPage() {
  return <Guard>{() => <Harvest />}</Guard>
}

function Harvest() {
  const [range, setRange] = useState({ from: addDays(0), to: addDays(27) })
  const { data, error, loading, reload } = useLoad(`/api/v1/fpo/harvest-calendar?from=${range.from}&to=${range.to}`)
  return (
    <Shell title="Harvest calendar" actions={<div className="flex gap-2 text-sm">
      <label className="grid text-xs font-semibold text-stone-600">From<input type="date" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} className="rounded-lg border border-stone-300 px-2 py-1" /></label>
      <label className="grid text-xs font-semibold text-stone-600">To<input type="date" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} className="rounded-lg border border-stone-300 px-2 py-1" /></label>
    </div>}>
      {error && <div className="mb-4"><ErrorBox error={error} retry={reload} /></div>}
      {loading && !data ? <Skeleton /> : data && <HarvestView d={data} />}
    </Shell>
  )
}

export function HarvestView({ d }) {
  if (!d.crops.length) return <Empty>No member has planned a harvest in these dates. Farmers add plans from the Panta Mitra app.</Empty>
  return (
    <div className="grid gap-4">
      <p className="text-sm text-stone-600">{d.basis}</p>
      {d.crops.map((c) => {
        const max = Math.max(1, ...c.days.map((x) => x.plannedKg))
        return (
          <Card key={c.crop} title={`${c.crop} · ${c.plannedKg.toLocaleString('en-IN')} kg planned${c.peakDay ? ` · busiest ${c.peakDay}` : ''}`}>
            <div className="grid grid-cols-7 gap-1" role="list" aria-label={`${c.crop} harvest days`}>
              {c.days.map((x) => (
                <div key={x.date} role="listitem" title={`${x.date}: ${x.plannedKg} kg planned, ${x.knownDemandKg} kg open demand`}
                  className="rounded-lg p-1.5 text-center text-[11px]" style={{ background: `rgba(220, 80, 40, ${0.08 + 0.6 * (x.plannedKg / max)})` }}>
                  <div className="font-semibold">{x.date.slice(5)}</div>
                  <div>{x.plannedKg ? `${Math.round(x.plannedKg / 100) / 10}t` : '·'}</div>
                  {x.knownDemandKg > 0 && <div className="text-leaf-800">↓{Math.round(x.knownDemandKg / 100) / 10}t</div>}
                </div>))}
            </div>
            <p className="mt-2 text-xs text-stone-500">Darker = more planned harvest. ↓ = buyer offers open that day (known demand only).</p>
          </Card>)
      })}
    </div>
  )
}

/* ── 7. Farmer performance ── */
export function FpoPerformancePage() {
  return <Guard>{() => <Performance />}</Guard>
}

function Performance() {
  const [sort, setSort] = useState('score')
  const { data, error, loading, reload } = useLoad(`/api/v1/fpo/farmers/performance?sort=${sort}`)
  return (
    <Shell title="Farmer performance" actions={<label className="text-sm">Sort <select value={sort} onChange={(e) => setSort(e.target.value)} className="rounded-lg border border-stone-300 px-2 py-1">
      <option value="score">Guidance score</option><option value="earnings">Earnings</option><option value="lots">Lots</option><option value="name">Name</option></select></label>}>
      {error && <div className="mb-4"><ErrorBox error={error} retry={reload} /></div>}
      {loading && !data ? <Skeleton /> : data && <PerformanceView d={data} />}
    </Shell>
  )
}

export function PerformanceView({ d }) {
  const t = d.totals
  return (
    <div className="grid gap-4">
      <p className="rounded-xl bg-stone-100 p-3 text-sm text-stone-700">{d.disclaimer}</p>
      <p className="text-sm">{t.farmers} farmers · {t.lotsReported} lots reported · {t.lotsRescued} rescued · {rupees(t.settledNetPaise)} earned · median score {t.medianScore ?? '—'} · <b>{t.needSupport}</b> may need support (score under 50)</p>
      {d.farmers.length === 0 ? <Empty>No member farmers yet.</Empty> : (
        <div className="overflow-x-auto rounded-2xl border border-stone-200 bg-white"><table className="w-full text-left text-sm">
          <thead className="bg-stone-50 text-stone-500"><tr><th className="p-2">Farmer</th><th>Lots</th><th>Rescued</th><th>Earned (ledger)</th><th>Extra vs mandi</th><th>Listing gap</th><th>Hours to accept</th><th>Score</th></tr></thead>
          <tbody>{d.farmers.map((f) => (
            <tr key={f.farmerId} className="border-t border-stone-100">
              <td className="p-2">{f.name || '—'}<div className="text-xs text-stone-500">{f.village} · {f.membershipStatus}</div></td>
              <td>{f.lots.reported}</td><td>{f.lots.rescued}</td><td>{rupees(f.earnings.settledNetPaise)}</td><td>{rupees(f.earnings.extraVsMandiPaise)}</td>
              <td>{f.listing.avgGapPct == null ? '—' : `${f.listing.avgGapPct}%`}</td><td>{f.responsiveness.avgHoursToAccept ?? '—'}</td>
              <td title={(f.score.parts || []).map((p) => `${p.component}: ${p.points} × ${p.weight}`).join('\n')}>{f.score.score == null ? <Pill>no data</Pill> : <Pill tone={f.score.score >= 70 ? 'leaf' : f.score.score >= 50 ? 'sun' : 'tomato'}>{f.score.score}</Pill>}</td>
            </tr>))}</tbody></table></div>)}
    </div>
  )
}

/* ── 8. Anomalies ── */
export function FpoAnomaliesPage() {
  return <Guard>{(isAdmin) => <Anomalies isAdmin={isAdmin} />}</Guard>
}

function Anomalies({ isAdmin }) {
  const [status, setStatus] = useState('open')
  const { data, error, loading, reload } = useLoad(`/api/v1/fpo/anomalies?status=${status}`)
  const [scan, setScan] = useState({ busy: false, msg: '' })
  const run = async () => {
    setScan({ busy: true, msg: '' })
    try { const r = await api('/api/v1/fpo/anomalies/scan', { method: 'POST' }); setScan({ busy: false, msg: `Scan done: ${r.found} signals (${r.created} new).` }); await reload() } catch (e) { setScan({ busy: false, msg: e.message }) }
  }
  return (
    <Shell title="Alerts" actions={<div className="flex items-center gap-2">
      <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-lg border border-stone-300 px-2 py-1.5 text-sm"><option value="open">Open</option><option value="confirmed">Confirmed</option><option value="reviewed_ok">Checked, fine</option><option value="dismissed">Dismissed</option><option value="all">All</option></select>
      <button onClick={run} disabled={scan.busy} className="inline-flex items-center gap-1 rounded-xl bg-soil-900 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"><ScanSearch size={14} /> {scan.busy ? 'Scanning…' : 'Scan now'}</button>
    </div>}>
      {scan.msg && <p role="status" className="mb-3 text-sm text-stone-700">{scan.msg}</p>}
      {error && <div className="mb-4"><ErrorBox error={error} retry={reload} /></div>}
      {loading && !data ? <Skeleton /> : data && <>
        <p className="mb-4 rounded-xl bg-stone-100 p-3 text-sm text-stone-700">{data.note}</p>
        {data.flags.length === 0 ? <Empty>No {status === 'all' ? '' : status.replace('_', ' ')} alerts. Run a scan to check the latest records.</Empty> :
          <div className="grid gap-3">{data.flags.map((f) => <FlagCard key={f.id} f={f} canReview={isAdmin} onDone={reload} />)}</div>}
      </>}
    </Shell>
  )
}

export function FlagCard({ f, canReview, onDone }) {
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [st, setSt] = useState({ busy: false, msg: '' })
  const decide = async (decision) => {
    setSt({ busy: true, msg: '' })
    try { await api(`/api/v1/fpo/anomalies/${f.id}/review`, { method: 'POST', body: { decision, note } }); setSt({ busy: false, msg: 'Saved' }); onDone?.() } catch (e) { setSt({ busy: false, msg: e.message }) }
  }
  const tone = f.severity === 'high' ? 'tomato' : f.severity === 'medium' ? 'sun' : 'stone'
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><Pill tone={tone}>{f.severity} · {f.score}</Pill> <span className="ml-1 font-bold">{f.title}</span></div>
        <div className="text-xs text-stone-500">{f.subjectLabel} · {f.active ? 'seen in latest scan' : 'no longer seen'} · {f.status.replace('_', ' ')}</div>
      </div>
      <p className="mt-2 text-sm text-stone-700">{f.explanation}</p>
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="mt-2 text-sm font-semibold text-leaf-700 underline">{open ? 'Hide' : 'Show'} evidence</button>
      {open && <pre className="mt-2 overflow-x-auto rounded-xl bg-stone-50 p-3 text-xs">{JSON.stringify(f.evidence, null, 2)}</pre>}
      {f.reviewNote && <p className="mt-2 text-xs text-stone-500">Review: {f.reviewNote}</p>}
      {canReview && f.status === 'open' && <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <input aria-label="Review note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="What you checked (required)" className="min-w-[16rem] flex-1 rounded-lg border border-stone-300 px-2 py-1.5" />
        {[['reviewed_ok', 'Checked, fine'], ['confirmed', 'Confirm concern'], ['dismissed', 'Dismiss']].map(([k, label]) =>
          <button key={k} disabled={st.busy || note.trim().length < 5} onClick={() => decide(k)} className="rounded-lg bg-white px-3 py-1.5 font-semibold shadow-sm disabled:opacity-40">{label}</button>)}
        {st.msg && <span role="status" className="text-xs">{st.msg}</span>}
      </div>}
    </Card>
  )
}

