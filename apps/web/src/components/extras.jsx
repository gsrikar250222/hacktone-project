import { useEffect, useState } from 'react'
import { BellRing, CloudRain, Download, Share2, Sun, Thermometer, Trash2, Volume2 } from 'lucide-react'
import { api, send } from '../lib/api'
import { day } from '../lib/labels'
import { bestMarket, weatherAdvice } from '../lib/insights'
import { priceForecast } from '../lib/agromath'
import { Btn, Field, field } from './portal'
import { Empty, ErrorState, Loading } from './states'

/* Small features that farmers and buyers use every day: weather advice, best price to sell, price alerts,
 * WhatsApp sharing, read-aloud in Telugu and installing the site as an app. None needs a paid key. */

// ── Weather (Open-Meteo: free, no key, CC BY 4.0) ─────────────────────────
const WEATHER_TEXT = {
  en: {
    title: 'Weather at your farm', rain: 'Rain likely', rainTip: 'Rain is likely in the next two days. Pick and cover what is ripe, keep picked crates dry and sell them first.',
    hot: 'Hot days ahead', hotTip: 'It will be very hot. Picked tomatoes soften fast: keep them in shade and sell within a day or two.',
    good: 'Good days to harvest and transport.', src: 'Weather: Open-Meteo.com (CC BY 4.0)', fail: 'Weather is not available right now.',
  },
  te: {
    title: 'మీ పొలం వద్ద వాతావరణం', rain: 'వర్షం పడే అవకాశం', rainTip: 'రాబోయే రెండు రోజుల్లో వర్షం పడే అవకాశం ఉంది. పండినవి కోసి కప్పండి, కోసిన పెట్టెలను పొడిగా ఉంచి ముందుగా అమ్మండి.',
    hot: 'ఎండ ఎక్కువ', hotTip: 'చాలా వేడిగా ఉంటుంది. కోసిన టమాటాలు త్వరగా మెత్తబడతాయి: నీడలో ఉంచి ఒకటి రెండు రోజుల్లో అమ్మండి.',
    good: 'కోతకు, రవాణాకు మంచి రోజులు.', src: 'వాతావరణం: Open-Meteo.com (CC BY 4.0)', fail: 'ప్రస్తుతం వాతావరణ సమాచారం అందుబాటులో లేదు.',
  },
}

export function WeatherCard({ lat, lng, lang = 'en' }) {
  const t = WEATHER_TEXT[lang] || WEATHER_TEXT.en
  const [state, setState] = useState({ data: null, error: null })
  useEffect(() => {
    if (lat == null || lng == null) return
    const url = `https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(3)}&longitude=${lng.toFixed(3)}` +
      '&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum&forecast_days=4&timezone=Asia%2FKolkata'
    let live = true
    fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((j) => live && setState({ data: weatherAdvice(j.daily), error: null }))
      .catch(() => live && setState({ data: null, error: t.fail }))
    return () => { live = false }
  }, [lat, lng, t.fail])
  if (state.error) return <p className="text-sm text-stone-500">{state.error}</p>
  if (!state.data) return <Loading rows={1} />
  const { days, kind } = state.data
  const tip = kind === 'rain' ? t.rainTip : kind === 'hot' ? t.hotTip : t.good
  return (
    <div>
      <div className={`mb-3 flex items-start gap-2 rounded-xl p-3 text-sm ${kind === 'good' ? 'bg-leaf-50 text-leaf-800' : 'bg-sun-300/30 text-soil-900'}`} role={kind === 'good' ? undefined : 'alert'}>
        {kind === 'rain' ? <CloudRain size={18} className="mt-0.5 shrink-0" /> : kind === 'hot' ? <Thermometer size={18} className="mt-0.5 shrink-0" /> : <Sun size={18} className="mt-0.5 shrink-0" />}
        <span>{kind !== 'good' && <b>{kind === 'rain' ? t.rain : t.hot}. </b>}{tip}</span>
      </div>
      <ul className="grid grid-cols-4 gap-2 text-center text-xs">
        {days.map((d) => (
          <li key={d.date} className="rounded-xl bg-stone-50 p-2">
            <div className="font-semibold">{new Date(d.date).toLocaleDateString(lang === 'te' ? 'te-IN' : 'en-IN', { weekday: 'short' })}</div>
            <div className="mt-1 text-sm font-bold">{Math.round(d.tmax)}°</div>
            <div className="text-stone-400">{Math.round(d.tmin)}°</div>
            <div className={d.rainProb >= 60 ? 'font-semibold text-sky-700' : 'text-stone-500'}>💧{d.rainProb}%</div>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[11px] text-stone-400">{t.src}</p>
    </div>
  )
}

// ── Best market to sell (from the mandi prices already loaded) ────────────
export function BestPriceHint({ items, lang = 'en' }) {
  const b = bestMarket(items)
  if (!b) return null
  const fc = priceForecast(items, 3)
  const trend = b.change == null ? '' : b.change > 2
    ? (lang === 'te' ? ` · ఈ వారం ${b.change}% పెరిగింది` : ` · up ${b.change}% this week`)
    : b.change < -2 ? (lang === 'te' ? ` · ఈ వారం ${-b.change}% తగ్గింది` : ` · down ${-b.change}% this week`)
      : (lang === 'te' ? ' · ఈ వారం స్థిరంగా ఉంది' : ' · steady this week')
  return (
    <p className="mb-3 rounded-xl bg-leaf-50 p-3 text-sm text-leaf-800">
      {lang === 'te' ? 'ఈ రోజు మంచి ధర: ' : 'Best price now: '}<b>₹{b.perKg.toFixed(1)}/kg</b> {lang === 'te' ? '' : 'at '}<b>{b.market}</b>
      <span className="text-leaf-700">{trend}</span>
      {fc && fc.r2 >= 0.5 && (
        <span className="mt-1 block text-xs text-leaf-700">
          {lang === 'te' ? 'రాబోయే 3 రోజుల అంచనా (సగటు): ' : 'Next 3 days, rough trend (average of mandis): '}
          {fc.next.map((x) => `₹${x}`).join(' → ')} {lang === 'te' ? '/kg' : 'per kg'}
          {fc.slopePerDay > 0 ? (lang === 'te' ? ' · ఆగితే ఎక్కువ రావచ్చు, కానీ పంట నిల్వను చూసుకోండి' : ' · waiting may pay, if your crop keeps') : fc.slopePerDay < 0 ? (lang === 'te' ? ' · త్వరగా అమ్మడం మంచిది' : ' · selling sooner is safer') : ''}
        </span>
      )}
    </p>
  )
}

// ── Price alerts ──────────────────────────────────────────────────────────
export function PriceAlerts({ crop, lang = 'en' }) {
  const [rows, setRows] = useState(null)
  const [err, setErr] = useState('')
  const [target, setTarget] = useState('')
  const [busy, setBusy] = useState(false)
  const load = () => api('/api/v1/price-alerts').then(setRows).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])
  const add = async (e) => {
    e.preventDefault(); setBusy(true); setErr('')
    try { await send('/api/v1/price-alerts', 'POST', { commodity: crop, targetPerKg: Number(target) }); setTarget(''); await load() } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }
  const remove = async (id) => { try { await send(`/api/v1/price-alerts/${id}`, 'DELETE'); await load() } catch (e2) { setErr(e2.message) } }
  const te = lang === 'te'
  return (
    <div>
      <form onSubmit={add} className="flex flex-wrap items-end gap-2">
        <Field label={te ? `${crop} ధర ఈ స్థాయికి చేరితే చెప్పండి (₹/kg)` : `Tell me when ${crop} reaches (₹/kg)`}>
          <input className={field} type="number" min="0.5" max="10000" step="0.5" required value={target} onChange={(e) => setTarget(e.target.value)} placeholder="20" />
        </Field>
        <Btn tone="green" busy={busy}><BellRing size={15} /> {te ? 'అలర్ట్ పెట్టండి' : 'Set alert'}</Btn>
      </form>
      {err && <div className="mt-2"><ErrorState error={err} /></div>}
      {!rows ? <div className="mt-3"><Loading rows={1} /></div> : rows.length === 0 ? <div className="mt-3"><Empty>{te ? 'ఇంకా అలర్ట్‌లు లేవు.' : 'No price alerts yet. We notify you the morning the price gets there.'}</Empty></div> : (
        <ul className="mt-3 space-y-2 text-sm">
          {rows.map((a) => (
            <li key={a.id} className="flex items-center justify-between gap-2 rounded-xl bg-stone-50 p-3">
              <span>{a.commodity} ≥ <b>₹{a.targetPerKg}/kg</b>{a.market ? ` at ${a.market}` : ''}
                <span className="block text-xs text-stone-500">{a.currentPerKg != null ? `Now ₹${a.currentPerKg}/kg at ${a.currentMarket}` : 'No fresh price yet'}{a.lastNotifiedAt ? ` · alerted ${day(a.lastNotifiedAt)}` : ''}</span>
              </span>
              <button type="button" aria-label={`Remove alert ${a.targetPerKg}`} onClick={() => remove(a.id)} className="rounded-lg p-2 text-stone-400 hover:bg-stone-100 hover:text-tomato-600"><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// ── WhatsApp share ────────────────────────────────────────────────────────
/** `getText` may be async (e.g. it fetches the lot's public link). The WhatsApp tab opens at once so the
 * browser does not block it as a pop-up, then gets its address when the text is ready. */
export function ShareWhatsApp({ getText, label = 'Share on WhatsApp' }) {
  const share = async () => {
    const tab = navigator.share ? null : window.open('about:blank', '_blank')
    let text
    try { text = await getText() } catch { tab?.close(); return }
    if (navigator.share) { try { await navigator.share({ text }); return } catch { /* cancelled */ return } }
    const href = `https://wa.me/?text=${encodeURIComponent(text)}`
    if (tab) tab.location.href = href
    else window.location.href = href
  }
  return (
    <button type="button" onClick={share} className="inline-flex items-center gap-1 text-sm font-semibold text-leaf-700 underline">
      <Share2 size={14} /> {label}
    </button>
  )
}

// ── Read aloud (browser speech, Telugu when the phone has the voice) ───────
export function ListenButton({ text, lang = 'en' }) {
  const ok = typeof window !== 'undefined' && 'speechSynthesis' in window
  if (!ok) return null
  const speak = () => {
    const u = new SpeechSynthesisUtterance(text)
    const want = lang === 'te' ? 'te' : 'en'
    const voice = window.speechSynthesis.getVoices().find((v) => v.lang?.toLowerCase().startsWith(want))
    u.lang = voice?.lang || (want === 'te' ? 'te-IN' : 'en-IN')
    if (voice) u.voice = voice
    u.rate = 0.9
    window.speechSynthesis.cancel()
    window.speechSynthesis.speak(u)
  }
  return (
    <button type="button" onClick={speak} aria-label={lang === 'te' ? 'వినండి' : 'Listen'} className="inline-flex items-center gap-1 text-sm font-semibold text-sky-700 underline">
      <Volume2 size={14} /> {lang === 'te' ? 'వినండి' : 'Listen'}
    </button>
  )
}

// ── Install as an app (PWA) ────────────────────────────────────────────────
let deferred = null
if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); deferred = e; window.dispatchEvent(new Event('pm-installable')) })
}

export function InstallApp({ lang = 'en' }) {
  const [can, setCan] = useState(() => Boolean(deferred))
  useEffect(() => {
    const on = () => setCan(true)
    window.addEventListener('pm-installable', on)
    return () => window.removeEventListener('pm-installable', on)
  }, [])
  if (!can) return null
  const install = async () => {
    if (!deferred) return
    deferred.prompt()
    await deferred.userChoice.catch(() => null)
    deferred = null
    setCan(false)
  }
  return <Btn tone="light" onClick={install}><Download size={15} /> {lang === 'te' ? 'యాప్‌గా ఇన్‌స్టాల్ చేయండి' : 'Install app'}</Btn>
}
