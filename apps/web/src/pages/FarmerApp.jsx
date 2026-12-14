import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Mic, Camera, ChevronLeft, Home, LineChart, ClipboardList, MapPin, Timer, Truck, CheckCircle2,
  AlertTriangle, RefreshCw, XCircle, Info, Sparkles, Bell, TrendingDown,
} from 'lucide-react'
import { PhoneFrame, StatusBar, Money, Reveal } from '../components/ui'
import { veggieBurst } from '../components/farm'
import { useStore } from '../lib/store'
import { CROPS, MANDI_PRICES, BUYER_TYPES, fmt } from '../lib/data'
import { spoilageHours } from '../lib/engine'

/* Page wrapper: explanation + phone */
export default function FarmerPage() {
  const { cancelBuyer, plan, resetDemo } = useStore()
  const top = plan.lines[0]
  return (
    <section className="mx-auto grid max-w-7xl items-start gap-12 px-6 pb-24 pt-32 lg:grid-cols-[1fr_auto]">
      <Reveal>
        <div className="text-sm font-semibold uppercase tracking-widest text-tomato-600">Farmer mobile app</div>
        <h1 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">One big button. Answers in Telugu.</h1>
        <p className="mt-4 max-w-xl text-lg text-stone-600">
          Ramesh's buyer cancelled 1,000 kg of tomatoes. Walk through his rescue: tap <b>SOS</b>, speak, snap a photo, get a plan.
        </p>
        <ol className="mt-8 space-y-3 text-sm text-stone-700">
          {['Tap the red SOS button', 'Tap the mic — AI fills the form from Telugu speech', 'Take a photo — AI grades quality and spoilage time', 'See the rescue plan with net earnings', 'Click “Simulate cancellation” below to see auto re-planning'].map((s, i) => (
            <li key={s} className="flex gap-3"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-soil-900 text-xs font-bold text-white">{i + 1}</span>{s}</li>
          ))}
        </ol>
        <div className="mt-8 flex flex-wrap gap-3">
          <button disabled={!top} onClick={() => top && cancelBuyer(top.buyer.id)}
            className="inline-flex items-center gap-2 rounded-xl bg-tomato-500 px-4 py-2.5 text-sm font-semibold text-white shadow hover:bg-tomato-400 disabled:opacity-40">
            <AlertTriangle size={16} /> Simulate cancellation{top ? ` (${top.buyer.name})` : ''}
          </button>
          <button onClick={resetDemo} className="rounded-xl border border-stone-300 px-4 py-2.5 text-sm font-semibold hover:bg-white">Reset demo</button>
        </div>
      </Reveal>
      <FarmerPhone />
    </section>
  )
}

/* ─────────── The phone app itself (also used on /demo) ─────────── */
export function FarmerPhone({ label }) {
  const [screen, setScreen] = useState('home')
  const [tab, setTab] = useState('home')
  const go = (s) => setScreen(s)
  return (
    <PhoneFrame label={label}>
      <div className="flex h-full flex-col">
        <StatusBar dark={screen === 'home' && tab === 'home'} />
        <div className="relative flex-1 overflow-hidden">
          <AnimatePresence mode="wait">
            <motion.div key={screen + tab} className="no-scrollbar absolute inset-0 overflow-y-auto"
              initial={{ opacity: 0, x: 30 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -30 }} transition={{ duration: 0.25 }}>
              {screen === 'home' && tab === 'home' && <HomeScreen onSOS={() => go('form')} onOpenPlan={() => go('plan')} />}
              {screen === 'home' && tab === 'prices' && <PricesScreen />}
              {screen === 'home' && tab === 'cases' && <CasesScreen onOpen={() => go('plan')} />}
              {screen === 'form' && <FormScreen onBack={() => go('home')} onNext={() => go('photo')} />}
              {screen === 'photo' && <PhotoScreen onBack={() => go('form')} onNext={() => go('search')} />}
              {screen === 'search' && <SearchScreen onDone={() => go('plan')} />}
              {screen === 'plan' && <PlanScreen onBack={() => { go('home'); setTab('home') }} onAccepted={() => go('done')} />}
              {screen === 'done' && <DoneScreen onHome={() => { go('home'); setTab('home') }} />}
            </motion.div>
          </AnimatePresence>
          <CancelWatcher active={screen === 'plan' || screen === 'done'} />
        </div>
        {screen === 'home' && <TabBar tab={tab} setTab={setTab} />}
      </div>
    </PhoneFrame>
  )
}

function TabBar({ tab, setTab }) {
  const { t } = useStore()
  const items = [['home', Home, t.home], ['prices', LineChart, t.prices], ['cases', ClipboardList, t.cases]]
  return (
    <div className="flex border-t border-stone-200 bg-white px-4 pb-5 pt-2">
      {items.map(([id, Icon, label]) => (
        <button key={id} onClick={() => setTab(id)} className={`relative flex flex-1 flex-col items-center gap-0.5 py-1 text-[11px] font-semibold ${tab === id ? 'text-tomato-600' : 'text-stone-400'}`}>
          {tab === id && <motion.span layoutId="tab-dot" className="absolute -top-2 h-1 w-8 rounded-full bg-tomato-500" />}
          <Icon size={20} />{label}
        </button>
      ))}
    </div>
  )
}

function Header({ title, onBack }) {
  const { t } = useStore()
  return (
    <div className="sticky top-0 z-10 flex items-center gap-2 bg-[#f6f8f4]/90 px-4 py-3 backdrop-blur">
      <button onClick={onBack} aria-label={t.back} className="grid h-8 w-8 place-items-center rounded-full bg-white shadow-sm"><ChevronLeft size={18} /></button>
      <div className="font-display font-bold">{title}</div>
    </div>
  )
}

/* HOME */
function HomeScreen({ onSOS, onOpenPlan }) {
  const { t, lang, accepted, plan } = useStore()
  return (
    <div className={lang === 'te' ? 'te' : ''}>
      <div className="-mt-10 rounded-b-[2rem] bg-gradient-to-b from-soil-900 to-soil-700 px-5 pb-8 pt-12 text-white">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs text-stone-300">{t.hello} 🙏</div>
            <div className="font-display text-xl font-bold">Ramesh Reddy</div>
            <div className="mt-0.5 flex items-center gap-1 text-xs text-stone-300"><MapPin size={12} /> Madanapalle, AP</div>
          </div>
          <div className="relative grid h-10 w-10 place-items-center rounded-full bg-white/10"><Bell size={18} /><span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-tomato-500" /></div>
        </div>
        {/* SOS */}
        <motion.button onClick={onSOS} whileTap={{ scale: 0.95 }} className="relative mx-auto mt-7 block">
          <span className="absolute inset-0 animate-pulsering rounded-full bg-tomato-500" />
          <span className="absolute inset-0 animate-pulsering rounded-full bg-tomato-500 [animation-delay:0.6s]" />
          <span className="relative grid h-36 w-36 place-items-center rounded-full bg-gradient-to-br from-tomato-400 to-tomato-700 shadow-2xl shadow-tomato-900/60 ring-8 ring-white/10">
            <span className="text-center">
              <span className="block font-display text-3xl font-extrabold tracking-wide">SOS</span>
              <span className="mt-1 block px-3 text-[11px] font-semibold leading-tight">{t.sos}</span>
            </span>
          </span>
        </motion.button>
        <p className="mt-5 text-center text-xs text-stone-300">{t.sosSub}</p>
      </div>

      <div className="space-y-4 p-4">
        {accepted && (
          <button onClick={onOpenPlan} className="flex w-full items-center gap-3 rounded-2xl bg-leaf-600 p-3.5 text-left text-white shadow">
            <Truck size={20} /><div className="flex-1"><div className="text-sm font-bold">HR-1041 · in transit</div><div className="text-xs text-leaf-100">{plan.lines.length} buyers · net {fmt(plan.net)}</div></div>
          </button>
        )}
        <div className="rounded-2xl bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between text-sm font-bold">{t.todayPrices}<span className="text-[10px] font-medium text-stone-400">AGMARKNET · demo</span></div>
          {MANDI_PRICES.slice(0, 3).map((m) => (
            <div key={m.market} className="flex items-center justify-between border-t border-stone-100 py-2 text-sm">
              <span>🍅 {m.market}</span>
              <span className="flex items-center gap-1.5 font-bold">₹{m.today}/kg <TrendingDown size={14} className="text-tomato-500" /></span>
            </div>
          ))}
        </div>
        <div className="rounded-2xl bg-sun-300/30 p-4 text-sm">
          <div className="font-bold">💡 Tip</div>
          <div className="mt-1 text-stone-700">Tomato prices are falling in Madanapalle. If your buyer cancels, tap SOS early — more buyers can reach you in time.</div>
        </div>
      </div>
    </div>
  )
}

/* SOS FORM with voice */
function FormScreen({ onBack, onNext }) {
  const { t, lot, setLot, lang } = useStore()
  const [listening, setListening] = useState(false)
  const [transcript, setTranscript] = useState('')
  const [reason, setReason] = useState(0)
  const timer = useRef()

  const startVoice = () => {
    // Demo: simulated Telugu speech → structured fields.
    // Production: Web Speech API (lang 'te-IN') or Bhashini / Whisper on the backend.
    const said = 'వెయ్యి కిలోల టమాటా, కొనుగోలుదారు రద్దు చేశారు, మదనపల్లె'
    setListening(true); setTranscript('')
    let i = 0
    clearInterval(timer.current)
    timer.current = setInterval(() => {
      i += 2; setTranscript(said.slice(0, i))
      if (i >= said.length) {
        clearInterval(timer.current); setListening(false)
        setLot((l) => ({ ...l, crop: 'Tomato', qtyKg: 1000, village: 'Madanapalle' })); setReason(0)
      }
    }, 60)
  }
  useEffect(() => () => clearInterval(timer.current), [])

  return (
    <div className={lang === 'te' ? 'te' : ''}>
      <Header title="SOS" onBack={onBack} />
      <div className="space-y-5 px-4 pb-6">
        {/* Voice */}
        <motion.button whileTap={{ scale: 0.97 }} onClick={startVoice}
          className={`flex w-full items-center gap-3 rounded-2xl p-4 text-left text-white shadow ${listening ? 'bg-tomato-500' : 'bg-soil-900'}`}>
          <span className="relative grid h-11 w-11 place-items-center rounded-full bg-white/15">
            {listening && <span className="absolute inset-0 animate-ping rounded-full bg-white/30" />}
            <Mic size={20} />
          </span>
          <div className="flex-1">
            <div className="text-sm font-bold">{listening ? t.listening : t.speak}</div>
            {listening ? (
              <div className="mt-1 flex h-4 items-end gap-0.5">
                {Array.from({ length: 22 }).map((_, i) => (
                  <motion.span key={i} className="w-1 rounded-full bg-white/80" animate={{ height: [4, 6 + ((i * 7) % 12), 4] }} transition={{ duration: 0.5, repeat: Infinity, delay: i * 0.03 }} />
                ))}
              </div>
            ) : <div className="text-xs text-stone-300">“1000 kg tomato, buyer cancelled”</div>}
          </div>
        </motion.button>
        {transcript && (
          <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="te rounded-2xl bg-white p-3 text-sm shadow-sm">
            <div className="mb-1 flex items-center gap-1 text-[10px] font-semibold uppercase text-leaf-700"><Sparkles size={11} /> AI heard</div>
            {transcript}
          </motion.div>
        )}

        <Field label={t.crop}>
          <div className="flex flex-wrap gap-2">
            {CROPS.map((c) => (
              <button key={c.id} onClick={() => setLot((l) => ({ ...l, crop: c.id }))}
                className={`rounded-xl px-3 py-2 text-sm font-semibold transition ${lot.crop === c.id ? 'bg-tomato-500 text-white shadow' : 'bg-white text-stone-700 shadow-sm'}`}>
                {c.emoji} {lang === 'te' ? c.te : c.id}
              </button>
            ))}
          </div>
        </Field>
        <Field label={t.qty}>
          <div className="flex items-center gap-2">
            <button onClick={() => setLot((l) => ({ ...l, qtyKg: Math.max(100, l.qtyKg - 100) }))} className="h-11 w-11 rounded-xl bg-white text-xl font-bold shadow-sm">−</button>
            <div className="flex-1 rounded-xl bg-white py-2.5 text-center font-display text-xl font-extrabold shadow-sm">{lot.qtyKg.toLocaleString('en-IN')}</div>
            <button onClick={() => setLot((l) => ({ ...l, qtyKg: l.qtyKg + 100 }))} className="h-11 w-11 rounded-xl bg-white text-xl font-bold shadow-sm">+</button>
          </div>
        </Field>
        <Field label={t.location}>
          <div className="flex items-center gap-2 rounded-xl bg-white p-3 text-sm shadow-sm"><MapPin size={16} className="text-tomato-500" /> {lot.village}, Annamayya dist. <span className="ml-auto text-[10px] font-semibold text-leaf-700">GPS ✓</span></div>
        </Field>
        <Field label={t.reason}>
          <div className="grid grid-cols-2 gap-2">
            {t.reasons.map((r, i) => (
              <button key={r} onClick={() => setReason(i)} className={`rounded-xl px-2 py-2.5 text-xs font-semibold ${reason === i ? 'bg-soil-900 text-white' : 'bg-white shadow-sm'}`}>{r}</button>
            ))}
          </div>
        </Field>
        <button onClick={onNext} className="w-full rounded-2xl bg-tomato-500 py-3.5 font-bold text-white shadow-lg shadow-tomato-500/30">{t.next} →</button>
      </div>
    </div>
  )
}

function Field({ label, children }) {
  return <div><div className="mb-2 text-xs font-bold uppercase tracking-wide text-stone-500">{label}</div>{children}</div>
}

/* PHOTO + AI GRADING */
function PhotoScreen({ onBack, onNext }) {
  const { t, lot, setLot } = useStore()
  const [stage, setStage] = useState('idle') // idle → scanning → done
  const hours = spoilageHours({ ripeness: 'ripe', shade: true, tempC: 33 })

  const capture = () => {
    // Production: send image to a vision model (e.g. fine-tuned MobileNet / YOLO on tomato grades).
    setStage('scanning')
    setTimeout(() => {
      setStage('done')
      setLot((l) => ({ ...l, gradeSplit: { A: 50, B: 30, C: 20 }, hoursLeft: hours }))
    }, 2200)
  }
  const tomatoes = ['🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅', '🍅']

  return (
    <div>
      <Header title={t.photo} onBack={onBack} />
      <div className="space-y-4 px-4 pb-6">
        <div className="relative aspect-[4/3] overflow-hidden rounded-3xl bg-gradient-to-br from-amber-800 to-amber-950 shadow-inner">
          <div className="grid h-full grid-cols-5 place-items-center p-4 text-4xl">
            {tomatoes.map((x, i) => (
              <span key={i} className={stage === 'done' ? (i % 5 === 4 ? 'opacity-50 grayscale-[60%]' : i % 5 === 3 ? 'opacity-80' : '') : ''}>{x}</span>
            ))}
          </div>
          {stage === 'scanning' && (
            <motion.div initial={{ top: 0 }} animate={{ top: ['0%', '95%', '0%'] }} transition={{ duration: 1.6, repeat: Infinity, ease: 'easeInOut' }}
              className="absolute inset-x-0 h-1 bg-leaf-300 shadow-[0_0_24px_6px_rgba(127,209,152,.8)]" />
          )}
          {stage === 'done' && (
            <>
              <motion.div initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} className="absolute left-3 top-3 rounded-lg border-2 border-leaf-300 px-2 py-0.5 text-[10px] font-bold text-leaf-200">A · fresh</motion.div>
              <motion.div initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.15 }} className="absolute bottom-3 right-3 rounded-lg border-2 border-sun-300 px-2 py-0.5 text-[10px] font-bold text-sun-300">C · soft</motion.div>
            </>
          )}
          <div className="absolute inset-3 rounded-2xl border-2 border-dashed border-white/30" />
        </div>

        {stage === 'idle' && (
          <motion.button whileTap={{ scale: 0.97 }} onClick={capture} className="flex w-full items-center justify-center gap-2 rounded-2xl bg-soil-900 py-3.5 font-bold text-white">
            <Camera size={18} /> {t.photo}
          </motion.button>
        )}
        {stage === 'scanning' && <div className="flex items-center justify-center gap-2 py-3 text-sm font-semibold text-stone-600"><RefreshCw size={16} className="animate-spin" /> {t.grading}</div>}

        {stage === 'done' && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="space-y-3">
            <div className="rounded-2xl bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center gap-1.5 text-sm font-bold"><Sparkles size={15} className="text-leaf-600" /> {t.gradeResult}</div>
              {[['A', lot.gradeSplit.A, 'bg-leaf-500', 'Firm, red — retail & hotels'], ['B', lot.gradeSplit.B, 'bg-sun-400', 'Minor marks — processors'], ['C', lot.gradeSplit.C, 'bg-tomato-400', 'Soft — pulp / ketchup']].map(([g, p, c, d], i) => (
                <div key={g} className="mb-2.5">
                  <div className="mb-1 flex justify-between text-xs"><span className="font-bold">Grade {g} <span className="font-normal text-stone-500">· {d}</span></span><span className="font-bold">{p}%</span></div>
                  <div className="h-2.5 overflow-hidden rounded-full bg-stone-100"><motion.div className={`h-full rounded-full ${c}`} initial={{ width: 0 }} animate={{ width: `${p}%` }} transition={{ delay: 0.2 + i * 0.15, duration: 0.7 }} /></div>
                </div>
              ))}
            </div>
            <div className="flex items-center gap-3 rounded-2xl bg-tomato-50 p-4">
              <div className="grid h-12 w-12 place-items-center rounded-xl bg-tomato-500 text-white"><Timer size={22} /></div>
              <div>
                <div className="font-display text-2xl font-extrabold text-tomato-700">{hours}h</div>
                <div className="text-xs text-tomato-800">{t.hoursLeft} · ripe · 33°C</div>
              </div>
            </div>
            <button onClick={onNext} className="w-full rounded-2xl bg-tomato-500 py-3.5 font-bold text-white shadow-lg shadow-tomato-500/30">{t.findPlan} →</button>
          </motion.div>
        )}
      </div>
    </div>
  )
}

/* SEARCH (radar animation) */
function SearchScreen({ onDone }) {
  const { t, buyers } = useStore()
  useEffect(() => { const id = setTimeout(onDone, 2600); return () => clearTimeout(id) }, [onDone])
  const dots = buyers.slice(0, 6).map((b, i) => ({ b, a: (i / 6) * Math.PI * 2 + 0.4, r: 60 + (i % 3) * 28 }))
  return (
    <div className="flex h-full flex-col items-center justify-center px-6 text-center">
      <div className="relative h-64 w-64">
        {[1, 2, 3].map((i) => <div key={i} className="absolute rounded-full border border-leaf-500/30" style={{ inset: `${(3 - i) * 32}px` }} />)}
        <motion.div animate={{ rotate: 360 }} transition={{ duration: 2, repeat: Infinity, ease: 'linear' }}
          className="absolute inset-0 rounded-full" style={{ background: 'conic-gradient(from 0deg, rgba(42,152,83,.35), transparent 30%)' }} />
        <div className="absolute left-1/2 top-1/2 grid h-12 w-12 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-tomato-500 text-2xl shadow-lg">🍅</div>
        {dots.map(({ b, a, r }, i) => (
          <motion.div key={b.id} initial={{ opacity: 0, scale: 0 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.3 + i * 0.3, type: 'spring' }}
            className="absolute grid h-9 w-9 place-items-center rounded-full bg-white text-lg shadow-md"
            style={{ left: `calc(50% + ${Math.cos(a) * r}px - 18px)`, top: `calc(50% + ${Math.sin(a) * r}px - 18px)` }}>
            {BUYER_TYPES[b.type].emoji}
          </motion.div>
        ))}
      </div>
      <div className="mt-8 font-display text-lg font-bold">{t.searching}</div>
      <div className="mt-2 text-sm text-stone-500">Checking {buyers.length} buyers · prices · capacity · transport · spoilage</div>
    </div>
  )
}

/* PLAN */
function PlanScreen({ onBack, onAccepted }) {
  const { t, plan, accepted, acceptPlan, lang } = useStore()
  const [showWhy, setShowWhy] = useState(false)
  const accept = () => {
    acceptPlan()
    veggieBurst({ y: 0.6 })
    onAccepted()
  }
  if (!plan.feasible) {
    return (
      <div className={lang === 'te' ? 'te' : ''}>
        <Header title="HR-1041" onBack={onBack} />
        <div className="px-6 pt-10 text-center">
          <div className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-stone-200"><XCircle size={30} className="text-stone-500" /></div>
          <div className="mt-4 font-display text-xl font-bold">{t.noPlan}</div>
          <p className="mt-2 text-sm text-stone-600">{t.noPlanSub}</p>
        </div>
      </div>
    )
  }
  return (
    <div className={lang === 'te' ? 'te' : ''}>
      <Header title="HR-1041 · Rescue plan" onBack={onBack} />
      <div className="space-y-4 px-4 pb-6">
        <motion.div layout className="rounded-3xl bg-gradient-to-br from-leaf-600 to-leaf-800 p-5 text-white shadow-lg">
          <div className="text-xs text-leaf-100">{t.youEarn}</div>
          <Money value={plan.net} className="font-display text-4xl font-extrabold" />
          <div className="mt-3 flex items-center justify-between rounded-2xl bg-white/10 px-3 py-2 text-xs">
            <span>{t.mandiOnly}: <s>{fmt(plan.baseline)}</s></span>
            <span className="font-bold text-sun-300">+<Money value={plan.extra} /> ({plan.upliftPct}%)</span>
          </div>
        </motion.div>

        <div className="space-y-2.5">
          <AnimatePresence initial={false}>
            {plan.lines.map((l, i) => (
              <motion.div key={l.buyer.id} layout initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -60, height: 0 }}
                transition={{ delay: i * 0.08 }} className="rounded-2xl bg-white p-3.5 shadow-sm">
                <div className="flex items-start gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-stone-100 text-xl">{BUYER_TYPES[l.buyer.type].emoji}</span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-bold">{l.buyer.name}</div>
                    <div className="text-[11px] text-stone-500">{l.buyer.city} · {l.km} km · {l.travelH}h</div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {l.items.map((it) => <span key={it.grade} className="rounded-md bg-stone-100 px-1.5 py-0.5 text-[10px] font-semibold">{it.kg} kg · {it.grade} · ₹{it.price}</span>)}
                    </div>
                  </div>
                  <div className="text-right"><div className="text-sm font-extrabold text-leaf-700">{fmt(l.net)}</div><div className="text-[10px] text-stone-400">−{fmt(l.costs)} costs</div></div>
                </div>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>

        <button onClick={() => setShowWhy(!showWhy)} className="flex items-center gap-1.5 text-xs font-semibold text-stone-600"><Info size={14} /> {t.why}</button>
        <AnimatePresence>
          {showWhy && (
            <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden rounded-2xl bg-white p-3 text-xs text-stone-600 shadow-sm">
              <p>Highest money after transport (₹0.4 + ₹0.012/km per kg) and handling (₹0.5/kg). Every buyer must receive before spoilage.</p>
              {plan.rejected.length > 0 && <div className="mt-2 font-semibold text-stone-800">{t.notPicked}:</div>}
              {plan.rejected.map((r) => <div key={r.buyer.id} className="mt-1 flex gap-1"><XCircle size={12} className="mt-0.5 shrink-0 text-stone-400" />{r.buyer.name} — {r.reason}</div>)}
            </motion.div>
          )}
        </AnimatePresence>

        {accepted
          ? <div className="flex items-center justify-center gap-2 rounded-2xl bg-leaf-100 py-3.5 text-sm font-bold text-leaf-800"><CheckCircle2 size={18} /> {t.accepted}</div>
          : <motion.button whileTap={{ scale: 0.97 }} onClick={accept} className="w-full rounded-2xl bg-tomato-500 py-3.5 font-bold text-white shadow-lg shadow-tomato-500/30">{t.accept} ✓</motion.button>}
      </div>
    </div>
  )
}

/* ACCEPTED */
function DoneScreen({ onHome }) {
  const { t, plan } = useStore()
  return (
    <div className="px-5 pt-6">
      <motion.div initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', bounce: 0.5 }} className="mx-auto grid h-20 w-20 place-items-center rounded-full bg-leaf-500 text-white shadow-xl shadow-leaf-500/40">
        <CheckCircle2 size={40} />
      </motion.div>
      <div className="mt-4 text-center font-display text-xl font-bold">{t.accepted}</div>
      <div className="mt-1 text-center text-sm text-stone-500">You earn <Money value={plan.net} className="font-bold text-leaf-700" /></div>
      <div className="mt-6 space-y-3">
        {plan.lines.map((l, i) => (
          <motion.div key={l.buyer.id} layout initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 + i * 0.1 }} className="rounded-2xl bg-white p-3 shadow-sm">
            <div className="flex items-center justify-between text-sm"><span className="font-bold">{BUYER_TYPES[l.buyer.type].emoji} {l.buyer.name}</span><span className="text-xs text-stone-500">{l.kg} kg</span></div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-stone-100">
              <motion.div className="h-full rounded-full bg-leaf-500" initial={{ width: '5%' }} animate={{ width: ['5%', '35%'] }} transition={{ duration: 2, delay: 0.4 + i * 0.2 }} />
            </div>
            <div className="mt-1.5 flex justify-between text-[10px] text-stone-400"><span>🚚 Truck assigned · pickup 6:30 AM</span><span>ETA {l.travelH}h</span></div>
          </motion.div>
        ))}
      </div>
      <button onClick={onHome} className="mt-6 w-full rounded-2xl bg-soil-900 py-3 text-sm font-bold text-white">{t.home}</button>
    </div>
  )
}

/* Shows the "buyer cancelled → replanning" overlay whenever the plan changes */
function CancelWatcher({ active }) {
  const { planVersion, events, t } = useStore()
  const [show, setShow] = useState(null)
  const seen = useRef(planVersion)
  useEffect(() => {
    if (planVersion === seen.current) return
    seen.current = planVersion
    const last = events[0]
    if (!active || !last || last.kind !== 'cancel') return
    setShow({ stage: 'alert', title: last.title })
    const a = setTimeout(() => setShow((s) => s && { ...s, stage: 'replan' }), 1300)
    const b = setTimeout(() => setShow((s) => s && { ...s, stage: 'ready' }), 2700)
    const c = setTimeout(() => setShow(null), 4000)
    return () => { clearTimeout(a); clearTimeout(b); clearTimeout(c) }
  }, [planVersion, events, active])

  return (
    <AnimatePresence>
      {show && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 z-20 grid place-items-center bg-soil-900/70 p-6 backdrop-blur-sm">
          <motion.div key={show.stage} initial={{ scale: 0.85, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="w-full rounded-3xl bg-white p-6 text-center shadow-2xl">
            {show.stage === 'alert' && (<><div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-tomato-100"><AlertTriangle className="text-tomato-600" /></div><div className="mt-3 font-display text-lg font-bold text-tomato-600">{t.buyerCancelled}</div><div className="mt-1 text-sm text-stone-500">{show.title}</div></>)}
            {show.stage === 'replan' && (<><RefreshCw className="mx-auto animate-spin text-sky-600" size={36} /><div className="mt-3 font-display text-lg font-bold">{t.replanning}</div></>)}
            {show.stage === 'ready' && (<><div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-leaf-100"><CheckCircle2 className="text-leaf-600" /></div><div className="mt-3 font-display text-lg font-bold text-leaf-700">{t.newPlan}</div></>)}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

/* PRICES TAB */
function PricesScreen() {
  const { t } = useStore()
  return (
    <div className="p-4">
      <div className="font-display text-xl font-bold">{t.todayPrices}</div>
      <div className="mb-4 text-xs text-stone-500">AGMARKNET · ₹/kg · demo data</div>
      <div className="space-y-2.5">
        {MANDI_PRICES.map((m, i) => {
          const max = Math.max(...m.trend)
          const pts = m.trend.map((v, j) => `${(j / 6) * 80},${28 - (v / max) * 24}`).join(' ')
          return (
            <motion.div key={m.market + m.crop} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }} className="flex items-center gap-3 rounded-2xl bg-white p-3 shadow-sm">
              <span className="text-2xl">{CROPS.find((c) => c.id === m.crop)?.emoji}</span>
              <div className="flex-1"><div className="text-sm font-bold">{m.market}</div><div className="text-[11px] text-stone-500">{m.crop}</div></div>
              <svg width="80" height="30"><polyline points={pts} fill="none" stroke="#f4432a" strokeWidth="2" strokeLinecap="round" /></svg>
              <div className="w-12 text-right font-bold">₹{m.today}</div>
            </motion.div>
          )
        })}
      </div>
    </div>
  )
}

/* CASES TAB */
function CasesScreen({ onOpen }) {
  const { t, cases } = useStore()
  const mine = [cases[0], { id: 'HR-0977', crop: 'Tomato', kg: 600, status: 'Rescued', recovered: 4300, baseline: 1800 }]
  return (
    <div className="p-4">
      <div className="mb-4 font-display text-xl font-bold">{t.myCases}</div>
      {mine.map((c) => (
        <button key={c.id} onClick={c.id === 'HR-1041' ? onOpen : undefined} className="mb-2.5 w-full rounded-2xl bg-white p-4 text-left shadow-sm">
          <div className="flex justify-between text-sm"><span className="font-bold">{c.id} · 🍅 {c.kg} kg</span><span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${c.status === 'Rescued' ? 'bg-leaf-100 text-leaf-800' : 'bg-sky-100 text-sky-800'}`}>{c.status}</span></div>
          {c.recovered > 0 && <div className="mt-1 text-xs text-stone-500">Earned {fmt(c.recovered)} vs {fmt(c.baseline)} at mandi</div>}
        </button>
      ))}
    </div>
  )
}
