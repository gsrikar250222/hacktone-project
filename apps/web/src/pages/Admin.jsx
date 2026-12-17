// DARE super admin console: platform health, alerts, escalations, FPOs, accounts, broadcast, audit log.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, AlertTriangle, Building2, CheckCircle2, Megaphone, ScrollText, Users, XCircle } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Card, ErrorBox, Guard, Shell, Skeleton, useLoad } from './Fpo'

const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`)
const when = (d) => (d ? new Date(d).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—')
const input = 'rounded-lg border border-stone-300 px-2 py-1.5 text-sm'
const SEV = { high: 'bg-tomato-100 text-tomato-700', medium: 'bg-sun-300 text-soil-900', low: 'bg-stone-100 text-stone-600' }

function Btn({ children, busy, tone = 'dark', ...p }) {
  const cls = tone === 'dark' ? 'bg-soil-900 text-white' : tone === 'red' ? 'bg-tomato-100 text-tomato-700' : 'bg-stone-100 text-soil-900'
  return <button {...p} disabled={busy || p.disabled} className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm font-semibold disabled:opacity-50 ${cls}`}>{busy ? '…' : children}</button>
}

async function post(path, body) {
  return api(path, { method: 'POST', body, headers: { 'Idempotency-Key': newKey() } })
}

export function AdminPage() {
  return <Guard>{() => <AdminGate />}</Guard>
}

function AdminGate() {
  const { user } = useAuth()
  if (user?.role !== 'super_admin') return <Shell title="Not available"><p>This console is for DARE super admins.</p></Shell>
  return <Console />
}

function Console() {
  const [tab, setTab] = useState('overview')
  const tabs = [['overview', 'Overview', Activity], ['alerts', 'Alerts', AlertTriangle], ['fpos', 'FPOs', Building2],
    ['users', 'Accounts', Users], ['broadcast', 'Broadcast', Megaphone], ['audit', 'Audit log', ScrollText]]
  return (
    <Shell title="DARE admin">
      <nav className="mb-4 flex flex-wrap gap-2" aria-label="Admin">
        {tabs.map(([k, label, Icon]) => (
          <button key={k} onClick={() => setTab(k)} className={`inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-sm font-semibold ${tab === k ? 'bg-soil-900 text-white' : 'bg-white text-stone-600'}`}><Icon size={14} /> {label}</button>
        ))}
      </nav>
      {tab === 'overview' ? <Overview /> : tab === 'alerts' ? <Alerts /> : tab === 'fpos' ? <Fpos /> : tab === 'users' ? <Accounts /> : tab === 'broadcast' ? <Broadcast /> : <Audit />}
    </Shell>
  )
}

const Stat = ({ label, value, bad }) => (
  <Card><div className={`text-2xl font-extrabold ${bad ? 'text-tomato-700' : ''}`}>{value}</div><div className="text-sm text-stone-500">{label}</div></Card>
)
const Ok = ({ ok, label }) => (
  <li className="flex items-center gap-2">{ok ? <CheckCircle2 size={16} className="text-leaf-600" /> : <XCircle size={16} className="text-tomato-600" />}{label}</li>
)

function Overview() {
  const { data, error, reload } = useLoad('/api/v1/admin/overview')
  if (error) return <ErrorBox error={error} retry={reload} />
  if (!data) return <Skeleton />
  const h = data.health
  return <>
    <div className="grid gap-4 sm:grid-cols-4">
      <Stat label="FPOs" value={data.fpos} />
      <Stat label="Open loads" value={data.openLoads} />
      <Stat label="Overdue payments" value={data.overduePayments} bad={data.overduePayments > 0} />
      <Stat label={`Open disputes (${data.escalatedDisputes} past deadline)`} value={data.openDisputes} bad={data.escalatedDisputes > 0} />
      <Stat label="Real lots rescued" value={data.realLotsRescued} />
      <Stat label="Real kg rescued" value={Math.round(data.realKgRescued).toLocaleString('en-IN')} />
    </div>
    <div className="mt-4 grid gap-4 lg:grid-cols-3">
      <Card title="System health">
        <ul className="space-y-2 text-sm">
          <Ok ok={h.database} label="Database reachable" />
          <Ok ok={h.ledgerReconciled} label={`Ledger reconciled${h.ledgerMismatches ? ` (${h.ledgerMismatches} mismatches)` : ''}`} />
          <Ok ok={h.failedJobs === 0} label={`${h.failedJobs} failed background jobs`} />
          <Ok ok={h.pendingJobs === 0} label={`${h.pendingJobs} jobs waiting over 5 minutes`} />
          <Ok ok={!!h.lastPriceSync} label={`Last mandi price sync: ${when(h.lastPriceSync)}`} />
        </ul>
      </Card>
      <Card title="People">
        <ul className="space-y-1 text-sm">{Object.entries(data.usersByRole).map(([r, n]) => <li key={r}>{r === 'None' ? 'not registered yet' : r.replace('_', ' ')}: <b>{n}</b></li>)}</ul>
      </Card>
      <Card title="Lots by status">
        <ul className="space-y-1 text-sm">{Object.entries(data.casesByStatus).map(([s, n]) => <li key={s}>{s.replace('_', ' ')}: <b>{n}</b></li>)}</ul>
      </Card>
    </div>
  </>
}

function Alerts() {
  const alerts = useLoad('/api/v1/admin/alerts')
  const esc = useLoad('/api/v1/admin/disputes?escalated=true')
  return <>
    <Card title="Signals to review" className="mb-4">
      {alerts.error ? <ErrorBox error={alerts.error} /> : !alerts.data ? <Skeleton /> : alerts.data.length === 0 ? <p className="text-sm text-stone-600">Nothing needs attention in the last 7 days.</p> : (
        <ul className="space-y-2">{alerts.data.map((a, i) => (
          <li key={i} className="flex items-start gap-2 text-sm"><span className={`rounded px-1.5 text-xs font-semibold ${SEV[a.severity]}`}>{a.severity}</span><span>{a.detail}</span></li>))}</ul>
      )}
      <p className="mt-3 text-xs text-stone-500">Alerts are prompts for a person to check. Nothing is blocked or penalised automatically.</p>
    </Card>
    <Card title="Disputes past their decision deadline">
      {!esc.data ? <Skeleton /> : esc.data.length === 0 ? <p className="text-sm text-stone-600">No escalations.</p> : (
        <table className="w-full text-left text-sm"><thead className="text-stone-500"><tr><th className="py-2">Lot</th><th>FPO</th><th>Reason</th><th>Raised by</th><th>Overdue</th></tr></thead>
          <tbody>{esc.data.map((d) => (
            <tr key={d.id} className="border-t border-stone-100"><td className="py-2"><Link className="underline" to={`/fpo/cases/${d.caseId}`}>{d.caseNo}</Link></td><td>{d.fpoName}</td><td>{d.reason.replace('_', ' ')}</td><td>{d.raisedByRole}</td><td className="text-tomato-700">{d.overdueHours} h</td></tr>))}</tbody></table>
      )}
    </Card>
  </>
}

function Fpos() {
  const { data, error, reload } = useLoad('/api/v1/admin/fpos')
  const blank = { name: '', registrationNo: '', district: '', lat: '', lng: '' }
  const [f, setF] = useState(blank)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg('')
    try { await post('/api/v1/admin/fpos', { ...f, lat: Number(f.lat), lng: Number(f.lng), registrationNo: f.registrationNo || null }); setF(blank); await reload() }
    catch (e2) { setMsg(e2.message) } finally { setBusy(false) }
  }
  return <>
    <Card title="Register an FPO" className="mb-4">
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <input aria-label="FPO name" required minLength={3} placeholder="FPO name" className={input} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input aria-label="Registration number" placeholder="Registration no." className={input} value={f.registrationNo} onChange={(e) => setF({ ...f, registrationNo: e.target.value })} />
        <input aria-label="District" required placeholder="District" className={input} value={f.district} onChange={(e) => setF({ ...f, district: e.target.value })} />
        <input aria-label="Latitude" required type="number" step="any" placeholder="Lat" className={`${input} w-24`} value={f.lat} onChange={(e) => setF({ ...f, lat: e.target.value })} />
        <input aria-label="Longitude" required type="number" step="any" placeholder="Lng" className={`${input} w-24`} value={f.lng} onChange={(e) => setF({ ...f, lng: e.target.value })} />
        <Btn busy={busy}>Register FPO</Btn>
      </form>
      {msg && <p role="alert" className="mt-2 text-sm text-tomato-700">{msg}</p>}
      <p className="mt-2 text-xs text-stone-500">Check the FPO's registration certificate before registering it. Then give its admin the FPO admin role under Accounts.</p>
    </Card>
    {error ? <ErrorBox error={error} retry={reload} /> : !data ? <Skeleton /> : (
      <Card><table className="w-full text-left text-sm"><thead className="text-stone-500"><tr><th className="py-2">FPO</th><th>District</th><th>Farmers</th><th>Staff</th><th>Open lots</th><th>Open disputes</th><th>Overdue payments</th></tr></thead>
        <tbody>{data.map((x) => (
          <tr key={x.id} className="border-t border-stone-100"><td className="py-2 font-semibold">{x.name}{x.isDemo && <span className="ml-2 rounded bg-stone-100 px-1.5 text-xs text-stone-500">sample</span>}</td>
            <td>{x.district}</td><td>{x.farmers}</td><td>{x.staff}</td><td>{x.openLots}</td><td>{x.openDisputes}</td><td className={x.overduePayments ? 'text-tomato-700' : ''}>{x.overduePayments}</td></tr>))}</tbody></table></Card>
    )}
  </>
}

function Accounts() {
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const { data, error, reload } = useLoad(`/api/v1/admin/users?limit=200${role ? `&role=${role}` : ''}${q.length >= 3 ? `&q=${encodeURIComponent(q)}` : ''}`)
  const fpos = useLoad('/api/v1/admin/fpos')
  const [busy, setBusy] = useState(null)
  const [msg, setMsg] = useState('')
  const [pick, setPick] = useState({})
  const act = async (id, path, body) => {
    setBusy(id); setMsg('')
    try { await post(path, body); await reload() } catch (e) { setMsg(e.message) } finally { setBusy(null) }
  }
  return <Card>
    <div className="mb-3 flex flex-wrap gap-2">
      <input aria-label="Search by phone or name" placeholder="Phone or name (3+ characters)" className={input} value={q} onChange={(e) => setQ(e.target.value)} />
      <select aria-label="Role" className={input} value={role} onChange={(e) => setRole(e.target.value)}>
        <option value="">All roles</option>{['farmer', 'buyer', 'transporter', 'fpo_admin', 'fpo_staff', 'super_admin', 'none'].map((r) => <option key={r} value={r}>{r}</option>)}
      </select>
    </div>
    {msg && <p role="alert" className="mb-2 text-sm text-tomato-700">{msg}</p>}
    {error ? <ErrorBox error={error} retry={reload} /> : !data ? <Skeleton /> : (
      <table className="w-full text-left text-sm"><thead className="text-stone-500"><tr><th className="py-2">Name</th><th>Phone</th><th>Role</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data.map((u) => (
          <tr key={u.id} className="border-t border-stone-100">
            <td className="py-2">{u.name || '—'}</td><td className="font-mono text-xs">{u.phone}</td><td>{u.role || 'not registered'}</td>
            <td className={u.status === 'suspended' ? 'text-tomato-700' : ''}>{u.status}</td>
            <td className="space-x-2 whitespace-nowrap py-2 text-right">
              {u.role !== 'super_admin' && (u.status === 'active'
                ? <Btn tone="red" busy={busy === u.id} onClick={() => { const reason = window.prompt('Reason for suspending this account?'); if (reason) act(u.id, `/api/v1/admin/users/${u.id}/status`, { status: 'suspended', reason }) }}>Suspend</Btn>
                : <Btn tone="light" busy={busy === u.id} onClick={() => act(u.id, `/api/v1/admin/users/${u.id}/status`, { status: 'active', reason: 'reviewed and reactivated' })}>Reactivate</Btn>)}
              {[null, 'fpo_admin', 'fpo_staff'].includes(u.role) && <>
                <select aria-label="FPO for staff role" className={input} value={pick[u.id]?.fpoId || ''} onChange={(e) => setPick({ ...pick, [u.id]: { ...pick[u.id], fpoId: e.target.value } })}>
                  <option value="">FPO…</option>{(fpos.data || []).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                </select>
                <select aria-label="Staff role" className={input} value={pick[u.id]?.role || 'fpo_staff'} onChange={(e) => setPick({ ...pick, [u.id]: { ...pick[u.id], role: e.target.value } })}>
                  <option value="fpo_staff">FPO staff</option><option value="fpo_admin">FPO admin</option>
                </select>
                <Btn tone="light" busy={busy === u.id} disabled={!pick[u.id]?.fpoId} onClick={() => act(u.id, `/api/v1/admin/users/${u.id}/fpo-role`, { role: pick[u.id]?.role || 'fpo_staff', fpoId: pick[u.id].fpoId })}>Set role</Btn>
              </>}
            </td>
          </tr>))}</tbody></table>
    )}
    <p className="mt-2 text-xs text-stone-500">Suspending signs the person out everywhere at once. Every change is written to the audit log with your reason.</p>
  </Card>
}

function Broadcast() {
  const fpos = useLoad('/api/v1/admin/fpos')
  const [f, setF] = useState({ role: 'farmer', fpoId: '', title: '', body: '' })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg('')
    try { const r = await post('/api/v1/admin/broadcast', { ...f, fpoId: f.fpoId || null }); setMsg(`Sent to ${r.recipients} people.`); setF({ ...f, title: '', body: '' }) }
    catch (e2) { setMsg(e2.message) } finally { setBusy(false) }
  }
  return <Card title="In-app announcement">
    <form onSubmit={submit} className="grid max-w-xl gap-2 text-sm">
      <div className="flex gap-2">
        <select aria-label="Send to" className={input} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
          {['farmer', 'buyer', 'transporter', 'fpo_admin', 'fpo_staff'].map((r) => <option key={r} value={r}>{r.replace('_', ' ')}s</option>)}
        </select>
        <select aria-label="FPO" className={input} value={f.fpoId} onChange={(e) => setF({ ...f, fpoId: e.target.value })}>
          <option value="">All FPOs</option>{(fpos.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </div>
      <input aria-label="Title" required minLength={3} maxLength={80} placeholder="Title" className={input} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
      <textarea aria-label="Message" required minLength={3} maxLength={500} rows={4} placeholder="Message" className={input} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
      <div><Btn busy={busy}>Send</Btn></div>
      {msg && <p role="status">{msg}</p>}
      <p className="text-xs text-stone-500">In-app only. SMS broadcasts cost money per message and need the person's consent, so they are not offered here.</p>
    </form>
  </Card>
}

function Audit() {
  const [entity, setEntity] = useState('')
  const [action, setAction] = useState('')
  const { data, error, reload } = useLoad(`/api/v1/admin/audit?limit=200${entity ? `&entity=${entity}` : ''}${action ? `&action=${encodeURIComponent(action)}` : ''}`)
  return <Card>
    <div className="mb-3 flex gap-2">
      <select aria-label="Entity" className={input} value={entity} onChange={(e) => setEntity(e.target.value)}>
        <option value="">All records</option>{['users', 'rescue_cases', 'rescue_plans', 'shipments', 'payments', 'disputes', 'ledger_journals', 'transporters', 'fpos', 'buyers'].map((x) => <option key={x}>{x}</option>)}
      </select>
      <input aria-label="Action" placeholder="action, e.g. payment.confirmed_received" className={`${input} w-72`} value={action} onChange={(e) => setAction(e.target.value)} />
    </div>
    {error ? <ErrorBox error={error} retry={reload} /> : !data ? <Skeleton /> : (
      <table className="w-full text-left text-xs"><thead className="text-stone-500"><tr><th className="py-2">When</th><th>Action</th><th>Record</th><th>Actor</th><th>IP</th></tr></thead>
        <tbody>{data.map((a, i) => (
          <tr key={i} className="border-t border-stone-100"><td className="py-1.5">{when(a.at)}</td><td className="font-semibold">{a.action}</td><td className="font-mono">{a.entity}/{a.entityId}</td><td className="font-mono">{a.actorId || 'system'}</td><td>{a.ip || '—'}</td></tr>))}</tbody></table>
    )}
  </Card>
}
