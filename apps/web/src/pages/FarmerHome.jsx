import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bell, BellRing, Calculator, CalendarDays, CheckCircle2, CloudSun, LineChart, Siren, Sprout, Truck } from 'lucide-react'
import { api, newKey, send } from '../lib/api'
import { useLang } from '../lib/lang'
import { CASE_REASON, CASE_STATUS, day, fmt, fromPaise, when } from '../lib/labels'
import { Badge, Btn, Field, Kpi, Page, Panel, RoleGate, SignOut, field } from '../components/portal'
import { Empty, ErrorState, Loading } from '../components/states'
import { FarmerOnboarding } from './Onboarding'
import { BestPriceHint, InstallApp, ListenButton, PriceAlerts, ShareWhatsApp, WeatherCard } from '../components/extras'
import { lotShareText } from '../lib/insights'

/* Farmer dashboard on the live API: money, rescue cases (with plan accept), mandi prices, harvests, alerts. */

const T = {
  en: {
    eyebrow: 'Farmer dashboard', hello: 'Namaskaram', sos: 'My sale failed: report a lot', received: 'Money received',
    owed: 'Still owed to you', settled: 'Sales after transport and commission', profit: 'Profit after your costs',
    expected: 'Expected from accepted loads (not received yet)', cases: 'My rescue cases', noCases: 'No rescue cases yet. When a sale fails, report the lot here and we find buyers.',
    prices: 'Mandi prices', noPrices: 'Mandi prices have not been updated yet. They refresh every morning.',
    harvests: 'Upcoming harvests', noHarvests: 'No harvests planned. Plan them in the Panta Mitra app to get selling advice.',
    alerts: 'Notifications', noAlerts: 'No notifications yet.', accept: 'Accept plan', youEarn: 'You earn', mandi: 'Mandi only',
    pending: 'Your FPO has not approved your membership yet.', findBuyers: 'Find buyers', tools: 'Farm tools', weather: 'Weather', priceAlerts: 'Price alerts', share: 'Share on WhatsApp',
  },
  te: {
    eyebrow: 'రైతు డాష్‌బోర్డ్', hello: 'నమస్కారం', sos: 'నా అమ్మకం విఫలమైంది: పంటను నమోదు చేయండి', received: 'అందిన డబ్బు',
    owed: 'ఇంకా రావలసినది', settled: 'రవాణా, కమీషన్ తర్వాత అమ్మకాలు', profit: 'మీ ఖర్చుల తర్వాత లాభం',
    expected: 'అంగీకరించిన లోడ్ల నుండి రావలసినది (ఇంకా అందలేదు)', cases: 'నా రెస్క్యూ కేసులు', noCases: 'ఇంకా కేసులు లేవు. అమ్మకం విఫలమైతే ఇక్కడ నమోదు చేయండి, మేము కొనుగోలుదారులను కనుగొంటాము.',
    prices: 'మండి ధరలు', noPrices: 'మండి ధరలు ఇంకా నవీకరించబడలేదు. ప్రతి ఉదయం నవీకరించబడతాయి.',
    harvests: 'రాబోయే కోతలు', noHarvests: 'కోతలు ప్లాన్ చేయలేదు. అమ్మకపు సలహా కోసం పంట మిత్ర యాప్‌లో ప్లాన్ చేయండి.',
    alerts: 'నోటిఫికేషన్లు', noAlerts: 'నోటిఫికేషన్లు లేవు.', accept: 'ప్లాన్ అంగీకరించండి', youEarn: 'మీకు వచ్చేది', mandi: 'మండి మాత్రమే',
    pending: 'మీ FPO ఇంకా మీ సభ్యత్వాన్ని ఆమోదించలేదు.', findBuyers: 'కొనుగోలుదారులను కనుగొనండి', tools: 'వ్యవసాయ లెక్కలు', weather: 'వాతావరణం', priceAlerts: 'ధర అలర్ట్‌లు', share: 'వాట్సాప్‌లో పంపండి',
  },
}

const STATUS_TONE = {
  plan_ready: 'bg-sun-300 text-soil-900', searching: 'bg-sky-100 text-sky-800', accepted: 'bg-leaf-100 text-leaf-800',
  in_transit: 'bg-sky-100 text-sky-800', rescued: 'bg-leaf-600 text-white', no_feasible_plan: 'bg-stone-200 text-stone-700',
}

export default function FarmerHome() {
  return <RoleGate role="farmer" title="Farmer dashboard">{(user) => <FarmerGate user={user} />}</RoleGate>
}

function FarmerGate({ user }) {
  const [me, setMe] = useState(null)
  const [err, setErr] = useState('')
  const load = useCallback(() => api('/api/v1/me').then((m) => { setMe(m); setErr('') }).catch((e) => setErr(e.message)), [])
  useEffect(() => { load() }, [load, user.role])
  if (err) return <Page title="Farmer dashboard"><ErrorState error={err} retry={load} /></Page>
  if (!me) return <Page title="Farmer dashboard"><Loading /></Page>
  if (!me.farmer) return <FarmerOnboarding user={me.user} onDone={setMe} />
  return <FarmerDashboard me={me} />
}

function useData(path) {
  const [s, set] = useState({ data: null, error: null })
  const load = useCallback(() => api(path).then((data) => set({ data, error: null }))
    .catch((e) => set((x) => ({ ...x, error: e.status === 0 ? 'You are offline.' : e.message }))), [path])
  useEffect(() => { load() }, [load])
  return { ...s, reload: load }
}

function FarmerDashboard({ me }) {
  const { lang } = useLang()
  const t = T[lang]
  const f = me.farmer
  const crop = f.crops?.[0] || 'Tomato'
  const profit = useData('/api/v1/farm/profit')
  const cases = useData('/api/v1/cases?limit=20')
  const prices = useData(`/api/v1/prices?commodity=${encodeURIComponent(crop)}&days=7`)
  const harvests = useData('/api/v1/farm/harvests')
  const notes = useData('/api/v1/notifications')
  const [reporting, setReporting] = useState(false)
  const [notice, setNotice] = useState('')
  const a = profit.data?.actual

  return (
    <Page eyebrow={t.eyebrow} title={`${t.hello}, ${me.user.name || 'farmer'}`} sub={[f.village, f.district].filter(Boolean).join(', ')}
      actions={<><Btn tone="red" onClick={() => setReporting((x) => !x)}><Siren size={15} /> {t.sos}</Btn><Link to="/tools" className="inline-flex items-center gap-1 rounded-xl bg-white px-3 py-2 text-sm font-semibold text-leaf-700 shadow-sm ring-1 ring-stone-200 hover:bg-leaf-50"><Calculator size={15} /> {t.tools}</Link><InstallApp lang={lang} /><SignOut /></>}>
      {f.membershipStatus === 'pending' && f.fpoId && <p className="mb-4 rounded-2xl bg-sun-300/30 p-3 text-sm">{t.pending}</p>}
      {reporting && <ReportLot crop={crop} crops={f.crops} onDone={(msg) => { setReporting(false); setNotice(msg); cases.reload() }} onCancel={() => setReporting(false)} />}
      {notice && <p role="status" className="mb-4 rounded-2xl bg-leaf-50 p-3 text-sm text-leaf-800">{notice}</p>}

      {profit.error ? <ErrorState error={profit.error} retry={profit.reload} /> : !a ? <Loading rows={1} /> : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Kpi label={t.received} value={fmt(fromPaise(a.receivedPaise))} tone="text-leaf-700" />
            <Kpi label={t.owed} value={fmt(fromPaise(a.stillOwedPaise))} tone={a.stillOwedPaise ? 'text-tomato-600' : 'text-soil-900'} />
            <Kpi label={t.settled} value={fmt(fromPaise(a.settledNetPaise))} hint={a.soldKg ? `${a.soldKg.toLocaleString('en-IN')} kg sold` : null} />
            <Kpi label={t.profit} value={fmt(fromPaise(a.profitPaise))} hint={a.expensesPaise ? `Costs ${fmt(fromPaise(a.expensesPaise))}` : null} />
          </div>
          {profit.data.estimate?.netPaise > 0 && (
            <p className="mt-3 text-sm text-stone-600">{t.expected}: <b>{fmt(fromPaise(profit.data.estimate.netPaise))}</b> · {profit.data.estimate.loads} loads</p>
          )}
        </>
      )}

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <Panel title={t.cases} right={<Sprout size={18} className="text-leaf-600" />}>
          {cases.error ? <ErrorState error={cases.error} retry={cases.reload} /> : !cases.data ? <Loading rows={2} />
            : cases.data.length === 0 ? <Empty>{t.noCases}</Empty>
              : <div className="space-y-3">{cases.data.map((c) => <CaseRow key={c.id} c={c} t={t} lang={lang} place={f.village} onChange={cases.reload} />)}</div>}
        </Panel>
        <div className="grid content-start gap-5">
          {f.location?.coordinates && (
            <Panel title={t.weather} right={<CloudSun size={18} className="text-leaf-600" />}>
              <WeatherCard lat={f.location.coordinates[1]} lng={f.location.coordinates[0]} lang={lang} />
            </Panel>
          )}
          <Panel title={`${t.prices} · ${crop}`} right={<LineChart size={18} className="text-leaf-600" />}>
            {prices.error ? <ErrorState error={prices.error} retry={prices.reload} /> : !prices.data ? <Loading rows={1} />
              : <><BestPriceHint items={prices.data.items} lang={lang} /><Prices data={prices.data} empty={t.noPrices} /></>}
          </Panel>
          <Panel title={t.priceAlerts} right={<BellRing size={18} className="text-leaf-600" />}>
            <PriceAlerts crop={crop} lang={lang} />
          </Panel>
          <Panel title={t.alerts} right={<Bell size={18} className="text-leaf-600" />}>
            {notes.error ? <ErrorState error={notes.error} retry={notes.reload} /> : !notes.data ? <Loading rows={1} />
              : notes.data.length === 0 ? <Empty>{t.noAlerts}</Empty> : (
                <ul className="space-y-2">{notes.data.slice(0, 6).map((n) => (
                  <li key={n.id} className={`rounded-xl p-3 text-sm ${n.readAt ? 'bg-stone-50' : 'bg-leaf-50'}`}>
                    <div className="font-semibold">{n.title}</div><div className="text-stone-600">{n.body}</div>
                    <div className="mt-1 text-xs text-stone-400">{when(n.createdAt)}</div>
                  </li>))}</ul>)}
          </Panel>
          <Panel title={t.harvests} right={<CalendarDays size={18} className="text-leaf-600" />}>
            {harvests.error ? <ErrorState error={harvests.error} retry={harvests.reload} /> : !harvests.data ? <Loading rows={1} />
              : harvests.data.length === 0 ? <Empty>{t.noHarvests}</Empty> : (
                <ul className="space-y-2">{harvests.data.map((h) => (
                  <li key={h.id} className="rounded-xl bg-stone-50 p-3 text-sm">
                    <div className="font-semibold">{h.crop} · {h.expectedQtyKg.toLocaleString('en-IN')} kg <span className="font-normal text-stone-500">(estimate)</span></div>
                    <div className="text-stone-600">{day(h.windowStart)} to {day(h.windowEnd)}</div>
                    {h.advice?.recommended?.date && <div className="mt-1 text-xs text-leaf-700">Suggested harvest day: {day(h.advice.recommended.date)}</div>}
                  </li>))}</ul>)}
          </Panel>
        </div>
      </div>
    </Page>
  )
}

function CaseRow({ c, t, lang, place, onChange }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const p = c.activePlan
  const run = async (fn) => { setBusy(true); setErr(''); try { await fn(); await onChange() } catch (e) { setErr(e.message) } finally { setBusy(false) } }
  const canAccept = c.status === 'plan_ready' && p?.feasible && p.status === 'proposed'
  const canPlan = ['searching', 'no_feasible_plan'].includes(c.status) && !p?.feasible
  return (
    <div className="rounded-2xl border border-stone-100 bg-stone-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-semibold">{c.crop} · {c.qtyKg.toLocaleString('en-IN')} kg <span className="font-mono text-xs text-stone-500">{c.caseNo}</span></div>
          <div className="text-xs text-stone-500">{CASE_REASON[c.reason] || c.reason} · reported {when(c.createdAt)}</div>
        </div>
        <Badge tone={STATUS_TONE[c.status]}>{CASE_STATUS[c.status] || c.status}</Badge>
      </div>
      {p?.feasible && (
        <div className="mt-3 grid gap-2 sm:grid-cols-[1fr_auto]">
          <ul className="space-y-1 text-sm">
            {p.lines.map((l) => <li key={l.buyerId} className="flex justify-between gap-2"><span><Truck size={13} className="mr-1 inline text-stone-400" />{l.buyerName} · {l.kg} kg</span><span className="font-semibold">{fmt(l.net)}</span></li>)}
          </ul>
          <div className="rounded-xl bg-white p-3 text-right">
            <div className="text-xs text-stone-500">{t.youEarn}</div>
            <div className="font-display text-xl font-extrabold text-leaf-700">{fmt(p.net)}</div>
            <div className="text-xs text-stone-400 line-through">{t.mandi} {fmt(p.baseline)}</div>
          </div>
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-4">
        {!['rescued', 'cancelled', 'expired'].includes(c.status) && <ShareWhatsApp label={t.share} getText={async () => lotShareText({ crop: c.crop, qtyKg: c.qtyKg, place, spoilageDeadline: c.spoilageDeadline,
          url: (await api(`/api/v1/lots/${c.id}/share-link`).catch(() => null))?.url })} />}
        <ListenButton lang={lang} text={p?.feasible
          ? (lang === 'te' ? `${c.crop} ${c.qtyKg} కిలోలు. ${p.lines.length} కొనుగోలుదారులు. మీకు ${Math.round(p.net)} రూపాయలు వస్తాయి. మండిలో ${Math.round(p.baseline)} రూపాయలు మాత్రమే.`
            : `${c.crop}, ${c.qtyKg} kilos. ${p.lines.length} buyers. You earn ${Math.round(p.net)} rupees after costs. The mandi pays only ${Math.round(p.baseline)} rupees.`)
          : `${c.crop}, ${c.qtyKg} ${lang === 'te' ? 'కిలోలు' : 'kilos'}. ${CASE_STATUS[c.status] || c.status}.`} />
      </div>
      {(canAccept || canPlan) && (
        <div className="mt-3 flex flex-wrap gap-2">
          {canAccept && <Btn tone="green" busy={busy} onClick={() => run(() => send(`/api/v1/cases/${c.id}/plans/${p.version}/accept`, 'POST'))}><CheckCircle2 size={15} /> {t.accept} · {fmt(p.net)}</Btn>}
          {canPlan && <Btn busy={busy} onClick={() => run(() => send(`/api/v1/cases/${c.id}/plan`, 'POST'))}>{t.findBuyers}</Btn>}
          <Link to={`/lot/${c.caseNo}`} className="self-center text-sm text-stone-500 underline">Lot history</Link>
        </div>
      )}
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
    </div>
  )
}

function Prices({ data, empty }) {
  if (!data.items.length) return <Empty>{empty}</Empty>
  // Latest row per market; API prices are ₹ per quintal (100 kg).
  const latest = new Map()
  for (const r of data.items) if (!latest.has(r.market) || latest.get(r.market).date < r.date) latest.set(r.market, r)
  const rows = [...latest.values()].sort((x, y) => y.modalPrice - x.modalPrice).slice(0, 6)
  return (
    <>
      <ul className="divide-y divide-stone-100 text-sm">
        {rows.map((r) => (
          <li key={r.market} className="flex justify-between py-2">
            <span>{r.market}<span className="block text-xs text-stone-400">{r.district} · {day(r.date)}</span></span>
            <span className="font-semibold">₹{(r.modalPrice / 100).toFixed(1)}/kg</span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-stone-400">AGMARKNET (data.gov.in) · updated {when(data.lastUpdated)}</p>
    </>
  )
}

function ReportLot({ crop, crops, onDone, onCancel }) {
  const [form, setForm] = useState({ crop, qtyKg: '', reason: 'buyer_cancelled', hoursLeft: '', notes: '', A: '', B: '', C: '' })
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [draftId] = useState(() => newKey().replace(/[^A-Za-z0-9_-]/g, '').slice(0, 32))
  const [photos, setPhotos] = useState([])
  const [voice, setVoice] = useState(null)
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))
  const gradeGiven = ['A', 'B', 'C'].some((g) => form[g] !== '')
  const gradeSum = ['A', 'B', 'C'].reduce((s, g) => s + (Number(form[g]) || 0), 0)
  const gradeOk = !gradeGiven || Math.abs(gradeSum - 100) <= 0.5
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const c = await send('/api/v1/cases', 'POST', {
        crop: form.crop, qtyKg: Number(form.qtyKg), reason: form.reason, hoursLeft: form.hoursLeft ? Number(form.hoursLeft) : null,
        notes: form.notes.trim() || null, confirmed: true, clientDraftId: draftId,
        grade: gradeGiven ? { A: Number(form.A) || 0, B: Number(form.B) || 0, C: Number(form.C) || 0 } : null,
      })
      let msg = `Lot ${c.caseNo} is saved. Buyers found for it appear below.`
      // Photos (graded by AI when the server has a grader) and a voice note go on the saved lot.
      const extra = []
      if (photos.length) {
        const fd = new FormData()
        photos.slice(0, 4).forEach((f) => fd.append('files', f))
        extra.push(send(`/api/v1/cases/${c.id}/photos`, 'POST', fd).catch((e2) => { msg += ` Photos were not saved: ${e2.message}.` }))
      }
      if (voice) {
        const fd = new FormData()
        fd.append('file', voice)
        fd.append('language', 'te')
        extra.push(send(`/api/v1/cases/${c.id}/voice`, 'POST', fd).catch((e2) => { msg += ` The voice note was not saved: ${e2.message}.` }))
      }
      await Promise.all(extra)
      try { await send(`/api/v1/cases/${c.id}/plan`, 'POST') } catch (e2) {
        // Saved, but planning waits for something (FPO approval, triage, a grade, fresh prices). Say what.
        msg = `Lot ${c.caseNo} is saved. Before we can find buyers: ${e2.message}.`
      }
      onDone(msg)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  const options = [...new Set([crop, ...(crops || []), 'Tomato', 'Onion', 'Chilli', 'Mango'])]
  return (
    <Panel title="Report a lot that needs buyers" className="mb-5">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <Field label="Crop"><select className={field} value={form.crop} onChange={set('crop')}>{options.map((o) => <option key={o}>{o}</option>)}</select></Field>
        <Field label="Quantity (kg)"><input className={field} type="number" required min="1" max="200000" value={form.qtyKg} onChange={set('qtyKg')} /></Field>
        <Field label="What happened?">
          <select className={field} value={form.reason} onChange={set('reason')}>{Object.entries(CASE_REASON).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        </Field>
        <Field label="Hours before it spoils (optional)" hint="Leave empty and we estimate it from the crop and weather.">
          <input className={field} type="number" min="1" max="720" value={form.hoursLeft} onChange={set('hoursLeft')} />
        </Field>
        <Field label="Quality split in % (optional)" hint={gradeOk ? 'Your estimate by eye: A best, C for processing. FPO staff check it at pickup.' : `A + B + C must add up to 100 (now ${gradeSum}).`}>
          <div className="grid grid-cols-3 gap-2">
            {['A', 'B', 'C'].map((g) => <input key={g} aria-label={`Grade ${g} %`} placeholder={g} className={field} type="number" min="0" max="100" value={form[g]} onChange={set(g)} />)}
          </div>
        </Field>
        <Field label="Notes for buyers (optional)"><input className={field} maxLength={500} value={form.notes} onChange={set('notes')} /></Field>
        <Field label="Photos of the lot (optional, up to 4)" hint={photos.length ? `${photos.length} photo${photos.length > 1 ? 's' : ''} chosen.` : 'Photos help buyers trust the grade and can grade the lot for you.'}>
          <input className={field} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" multiple
            onChange={(e) => setPhotos([...e.target.files].slice(0, 4))} />
        </Field>
        <Field label="Voice note (optional)" hint="Say in Telugu what happened. Record it on your phone and choose the file.">
          <input className={field} type="file" accept="audio/*" capture onChange={(e) => setVoice(e.target.files[0] || null)} />
        </Field>
        <div className="sm:col-span-2">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} /> I checked these details. Send them to buyers.</label>
        </div>
        {err && <div className="sm:col-span-2"><ErrorState error={err} /></div>}
        <div className="flex gap-2 sm:col-span-2">
          <Btn tone="red" busy={busy} disabled={!checked || !gradeOk}>Send and find buyers</Btn>
          <Btn type="button" tone="light" onClick={onCancel}>Cancel</Btn>
        </div>
      </form>
    </Panel>
  )
}
