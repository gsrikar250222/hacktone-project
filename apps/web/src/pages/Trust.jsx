// Trust features: public QR lot page, lot QR + history card, buyer reliability badge, printable receipt.
import { useEffect, useState } from 'react'
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'
import { CheckCircle2, Printer, QrCode, ShieldCheck } from 'lucide-react'
import { api, apiEnabled, fmtINR } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Card, ErrorBox, Skeleton, useLoad } from './Fpo'

const when = (d) => (d ? new Date(d).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—')

function Page({ title, children }) {
  return (
    <section className="mx-auto max-w-3xl px-6 pb-24 pt-28">
      <h1 className="font-display text-3xl font-extrabold tracking-tight">{title}</h1>
      <div className="mt-6">{children}</div>
    </section>
  )
}

function Timeline({ items }) {
  if (!items?.length) return <p className="text-sm text-stone-500">No events yet.</p>
  return (
    <ol className="relative space-y-3 border-l-2 border-leaf-200 pl-5">
      {items.map((e, i) => (
        <li key={i}>
          <span className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full bg-leaf-500" aria-hidden="true" />
          <div className="text-sm font-semibold capitalize">{e.label}</div>
          <div className="text-xs text-stone-500">{when(e.at)}</div>
        </li>
      ))}
    </ol>
  )
}

const GradeLine = ({ g }) => (g ? <span>A {g.A}% · B {g.B}% · C {g.C}%</span> : '—')

// Public page opened by scanning a lot's QR code. Shows no people, prices or places.
export function LotPublicPage() {
  const { caseNo } = useParams()
  const [params] = useSearchParams()
  const [state, setState] = useState({ loading: apiEnabled, data: null, error: null })
  useEffect(() => {
    if (!apiEnabled) return
    api(`/api/v1/public/lots/${encodeURIComponent(caseNo)}?t=${encodeURIComponent(params.get('t') || '')}`, { auth: false })
      .then((data) => setState({ loading: false, data, error: null }))
      .catch((error) => setState({ loading: false, data: null, error }))
  }, [caseNo, params])
  if (!apiEnabled) return <Page title={`Lot ${caseNo}`}><p className="text-stone-600">Lot tracking needs the Panta Mitra server, and this website is not connected to it.</p></Page>
  if (state.loading) return <Page title={`Lot ${caseNo}`}><Skeleton /></Page>
  if (state.error) return <Page title={`Lot ${caseNo}`}><ErrorBox error={[400, 403, 404, 422].includes(state.error.status) ? 'This QR code is not valid for any lot.' : state.error} /></Page>
  const d = state.data
  return (
    <Page title={`Lot ${d.caseNo}`}>
      <Card title={<span className="inline-flex items-center gap-2"><ShieldCheck size={18} className="text-leaf-600" /> Verified by DARE</span>}>
        <dl className="grid grid-cols-2 gap-y-2 text-sm">
          <dt className="text-stone-500">Crop</dt><dd className="font-semibold">{d.crop}</dd>
          <dt className="text-stone-500">Reported</dt><dd>{d.qtyKg.toLocaleString('en-IN')} kg{d.qtyWeighedKg != null && ` · weighed ${d.qtyWeighedKg.toLocaleString('en-IN')} kg`}</dd>
          <dt className="text-stone-500">Grade</dt><dd><GradeLine g={d.grade} /></dd>
          <dt className="text-stone-500">Status</dt><dd className="capitalize">{d.status.replace('_', ' ')}</dd>
          <dt className="text-stone-500">FPO</dt><dd>{d.fpoName || '—'}</dd>
        </dl>
      </Card>
      <div className="mt-4"><Card title="History"><Timeline items={d.milestones} /></Card></div>
    </Page>
  )
}

// QR code + full timeline for signed-in parties (used on the FPO case page).
export function LotCard({ caseId }) {
  const { data, error } = useLoad(`/api/v1/lots/${caseId}/history`)
  const [qr, setQr] = useState(null)
  useEffect(() => {
    api(`/api/v1/lots/${caseId}/qr.svg`).then((svg) => setQr(`data:image/svg+xml;utf8,${encodeURIComponent(svg)}`)).catch(() => setQr(null))
  }, [caseId])
  return (
    <Card title={<span className="inline-flex items-center gap-2"><QrCode size={18} /> Lot QR and history</span>}>
      {error && <ErrorBox error={error} />}
      <div className="grid gap-4 sm:grid-cols-[160px_1fr]">
        <div>
          {qr ? <img src={qr} alt={`QR code for lot ${data?.caseNo || ''}`} className="w-40 rounded-xl border border-stone-200 bg-white" /> : <div className="h-40 w-40 animate-pulse rounded-xl bg-stone-100" />}
          {data && <p className="mt-2 text-xs text-stone-500">Print and stick on the crates. Scanning shows the lot history without names or prices. <a className="underline" href={data.qrUrl} target="_blank" rel="noreferrer">Open public page</a></p>}
        </div>
        {data ? <Timeline items={data.timeline} /> : !error && <Skeleton />}
      </div>
    </Card>
  )
}

const BAND = { strong: 'bg-leaf-100 text-leaf-800', fair: 'bg-sun-300 text-soil-900', weak: 'bg-tomato-100 text-tomato-700', new: 'bg-stone-100 text-stone-600' }

export function ReliabilityBadge({ buyerId, path }) {
  const [r, setR] = useState(null)
  useEffect(() => {
    api(path || `/api/v1/fpo/buyers/${buyerId}/reliability`).then(setR).catch(() => setR(null))
  }, [buyerId, path])
  if (!r) return <span className="text-xs text-stone-400">…</span>
  return (
    <span title={r.explain.join('\n')} className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${BAND[r.band]}`}>
      {r.score == null ? 'New buyer' : `${r.score}/100 · ${r.band}`}
    </span>
  )
}

// Buyer's own track record (buyer portal).
export function ReliabilityCard() {
  const { data } = useLoad('/api/v1/buyer/reliability')
  if (!data) return null
  return (
    <Card title="Your reliability score">
      <div className="flex items-center gap-3">
        <span className="font-display text-3xl font-extrabold">{data.score ?? '—'}</span>
        <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${BAND[data.band]}`}>{data.band}</span>
      </div>
      <ul className="mt-3 space-y-1 text-sm text-stone-600">{data.explain.map((e) => <li key={e}>{e}</li>)}</ul>
      <p className="mt-2 text-xs text-stone-500">Last {data.windowDays} days. FPOs see this score before they plan loads with you.</p>
    </Card>
  )
}

// Any party to the payment (farmer, buyer, their FPO) may open it; the API enforces who.
export function ReceiptPage() {
  const { id } = useParams()
  const { user, ready } = useAuth()
  if (!apiEnabled) return <Page title="Receipt"><p className="text-stone-600">Receipts need the Panta Mitra server, and this website is not connected to it.</p></Page>
  if (!ready) return <Page title="Receipt"><Skeleton /></Page>
  if (!user) return <Navigate to="/login" replace />
  return <Receipt id={id} />
}

export function Receipt({ id }) {
  const { data, error } = useLoad(`/api/v1/payments/${id}/receipt`)
  if (error) return <Page title="Receipt"><ErrorBox error={error} /></Page>
  if (!data) return <Page title="Receipt"><Skeleton /></Page>
  return (
    <Page title="Payment receipt">
      <div className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm print:shadow-none">
        <div className="flex items-start justify-between">
          <div><div className="text-xs text-stone-500">Receipt no.</div><div className="font-mono font-bold">{data.receiptNo}</div></div>
          <span className="inline-flex items-center gap-1 rounded-full bg-leaf-100 px-2.5 py-1 text-xs font-semibold text-leaf-800"><CheckCircle2 size={14} /> Received</span>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-y-2 text-sm">
          <dt className="text-stone-500">Lot</dt><dd>{data.caseNo} · {data.crop}</dd>
          <dt className="text-stone-500">Farmer</dt><dd>{data.farmerName || '—'}</dd>
          <dt className="text-stone-500">Buyer</dt><dd>{data.buyerName || '—'}</dd>
          <dt className="text-stone-500">FPO</dt><dd>{data.fpoName || '—'}</dd>
          <dt className="text-stone-500">Quantity accepted</dt><dd>{data.kg != null ? `${data.kg.toLocaleString('en-IN')} kg` : '—'}</dd>
          <dt className="text-stone-500">Amount due</dt><dd>{fmtINR(data.amountPaise / 100)}</dd>
          <dt className="text-stone-500">Amount received</dt><dd className="font-bold">{fmtINR(data.receivedPaise / 100)}</dd>
          <dt className="text-stone-500">Method · reference</dt><dd>{data.method || '—'} · {data.reference || '—'}</dd>
          <dt className="text-stone-500">Confirmed</dt><dd>{when(data.paidAt)} by {data.confirmedByRole?.replace('_', ' ') || '—'}</dd>
          <dt className="text-stone-500">Ledger entry</dt><dd className="font-mono text-xs">{data.ledgerJournalId || '—'}</dd>
        </dl>
        <p className="mt-4 text-xs text-stone-500">{data.note}</p>
      </div>
      <div className="mt-4 flex gap-2 print:hidden">
        <button onClick={() => window.print()} className="inline-flex items-center gap-1 rounded-xl bg-soil-900 px-3 py-2 text-sm font-semibold text-white"><Printer size={14} /> Print or save as PDF</button>
        <Link to="/fpo/money" className="rounded-xl bg-white px-3 py-2 text-sm font-semibold shadow-sm">Back</Link>
      </div>
    </Page>
  )
}
