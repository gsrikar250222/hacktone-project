import { useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { Package, Radar, PlusCircle, MapPin, Timer, CheckCircle2, XCircle, Star } from 'lucide-react'
import { PhoneFrame, StatusBar, Reveal } from '../components/ui'
import { useStore } from '../lib/store'
import { BUYER_TYPES, PLACES, fmt } from '../lib/data'
import { distanceKm } from '../lib/engine'

export default function BuyerPage() {
  return (
    <section className="mx-auto grid max-w-7xl items-start gap-12 px-6 pb-24 pt-32 lg:grid-cols-[1fr_auto]">
      <Reveal>
        <div className="text-sm font-semibold uppercase tracking-widest text-violet-600">Buyer mobile app</div>
        <h1 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">Buyers get cheap, graded produce. Farmers get rescued.</h1>
        <p className="mt-4 max-w-xl text-lg text-stone-600">
          Processors, hotels, retailers and cold storages post how much they can take today. They get instant alerts about surplus nearby —
          which is how the rescue network fills itself.
        </p>
        <ul className="mt-8 space-y-3 text-sm text-stone-700">
          {['Switch between buyer accounts at the top of the app', 'Loads tab: confirm or cancel rescue loads assigned to you', 'Surplus tab: live stuck lots near you, with AI grade and hours left', 'Post tab: add your capacity — the farmer’s plan updates instantly'].map((s) => (
            <li key={s} className="flex gap-2"><CheckCircle2 size={18} className="shrink-0 text-violet-600" />{s}</li>
          ))}
        </ul>
      </Reveal>
      <BuyerPhone />
    </section>
  )
}

export function BuyerPhone({ label }) {
  const { buyers } = useStore()
  const [me, setMe] = useState('b3')
  const [tab, setTab] = useState('loads')
  const buyer = buyers.find((b) => b.id === me) ?? buyers[0]
  return (
    <PhoneFrame label={label}>
      <div className="flex h-full flex-col">
        <StatusBar dark />
        <div className="-mt-10 bg-gradient-to-br from-violet-700 to-violet-900 px-5 pb-5 pt-12 text-white">
          <div className="text-xs text-violet-200">Buyer account</div>
          <select value={me} onChange={(e) => setMe(e.target.value)}
            className="mt-1 w-full rounded-xl bg-white/10 px-3 py-2 text-sm font-bold text-white outline-none [&>option]:text-soil-900">
            {buyers.filter((b) => b.type !== 'mandi').map((b) => <option key={b.id} value={b.id}>{BUYER_TYPES[b.type].emoji} {b.name}</option>)}
          </select>
          <div className="mt-3 flex gap-2 text-[11px]">
            <span className="rounded-full bg-white/15 px-2 py-1">{BUYER_TYPES[buyer.type].label}</span>
            <span className="flex items-center gap-1 rounded-full bg-white/15 px-2 py-1"><Star size={11} /> {buyer.rating}</span>
            <span className="rounded-full bg-white/15 px-2 py-1">{buyer.capacityKg.toLocaleString('en-IN')} kg/day</span>
          </div>
        </div>
        <div className="relative flex-1 overflow-hidden">
          <AnimatePresence mode="wait">
            <motion.div key={tab + me} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="no-scrollbar absolute inset-0 overflow-y-auto p-4">
              {tab === 'loads' && <Loads buyer={buyer} />}
              {tab === 'surplus' && <Surplus buyer={buyer} />}
              {tab === 'post' && <Post onDone={() => setTab('loads')} />}
            </motion.div>
          </AnimatePresence>
        </div>
        <div className="flex border-t border-stone-200 bg-white px-4 pb-5 pt-2">
          {[['loads', Package, 'Loads'], ['surplus', Radar, 'Surplus'], ['post', PlusCircle, 'Post']].map(([id, Icon, l]) => (
            <button key={id} onClick={() => setTab(id)} className={`relative flex flex-1 flex-col items-center gap-0.5 py-1 text-[11px] font-semibold ${tab === id ? 'text-violet-700' : 'text-stone-400'}`}>
              {tab === id && <motion.span layoutId="btab" className="absolute -top-2 h-1 w-8 rounded-full bg-violet-600" />}
              <Icon size={20} />{l}
            </button>
          ))}
        </div>
      </div>
    </PhoneFrame>
  )
}

function Loads({ buyer }) {
  const { plan, cancelBuyer, accepted } = useStore()
  const line = plan.lines.find((l) => l.buyer.id === buyer.id)
  if (buyer.status === 'cancelled') {
    return <Empty icon={XCircle} title="You cancelled this load" body="The farmer was re-routed to other buyers automatically." />
  }
  if (!line) return <Empty icon={Package} title="No loads assigned yet" body="Check the Surplus tab or post more capacity." />
  return (
    <div className="space-y-3">
      <div className="text-xs font-bold uppercase tracking-wide text-stone-500">Incoming rescue load</div>
      <motion.div layout className="rounded-2xl bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <div className="font-display text-lg font-bold">🍅 {line.kg} kg tomato</div>
          <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${accepted ? 'bg-leaf-100 text-leaf-800' : 'bg-amber-100 text-amber-800'}`}>{accepted ? 'Farmer accepted' : 'Awaiting farmer'}</span>
        </div>
        <div className="mt-1 flex items-center gap-1 text-xs text-stone-500"><MapPin size={12} /> Ramesh Reddy · Madanapalle · {line.km} km</div>
        <div className="mt-3 grid grid-cols-3 gap-2 text-center text-xs">
          {line.items.map((it) => <div key={it.grade} className="rounded-xl bg-stone-50 p-2"><div className="font-bold">Grade {it.grade}</div><div className="text-stone-500">{it.kg} kg · ₹{it.price}</div></div>)}
          <div className="rounded-xl bg-violet-50 p-2"><div className="font-bold text-violet-800">You pay</div><div className="text-violet-700">{fmt(line.gross)}</div></div>
        </div>
        <div className="mt-3 flex items-center gap-1.5 rounded-xl bg-tomato-50 px-3 py-2 text-xs text-tomato-800"><Timer size={13} /> Arrives in ~{line.travelH}h · AI quality report attached</div>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <button onClick={() => cancelBuyer(buyer.id)} className="rounded-xl border border-tomato-200 py-2.5 text-sm font-bold text-tomato-600 hover:bg-tomato-50">Cancel load</button>
          <button className="rounded-xl bg-violet-700 py-2.5 text-sm font-bold text-white">Confirm ✓</button>
        </div>
      </motion.div>
      <p className="px-1 text-[11px] text-stone-400">Tip for the demo: tap “Cancel load” and watch the farmer’s phone re-plan.</p>
    </div>
  )
}

function Surplus({ buyer }) {
  const { cases, lot } = useStore()
  const live = cases.filter((c) => c.status === 'Live' || c.status === 'In transit')
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-stone-500">
        <span className="relative flex h-2 w-2"><span className="absolute h-full w-full animate-ping rounded-full bg-tomato-500 opacity-70" /><span className="relative h-2 w-2 rounded-full bg-tomato-500" /></span>
        Stuck lots near you
      </div>
      {live.map((c, i) => {
        const km = distanceKm(buyer.location, PLACES[c.village] ?? lot.location)
        return (
          <motion.div key={c.id} initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.08 }} className="rounded-2xl bg-white p-4 shadow-sm">
            <div className="flex justify-between"><span className="font-bold">🍅 {c.kg.toLocaleString('en-IN')} kg</span><span className="text-xs font-semibold text-tomato-600">⏱ {c.hoursLeft}h left</span></div>
            <div className="mt-0.5 text-xs text-stone-500">{c.village} · {km} km · {c.reason}</div>
            <div className="mt-2 flex gap-1 text-[10px] font-semibold">
              <span className="rounded bg-leaf-100 px-1.5 py-0.5 text-leaf-800">A 50%</span>
              <span className="rounded bg-amber-100 px-1.5 py-0.5 text-amber-800">B 30%</span>
              <span className="rounded bg-tomato-100 px-1.5 py-0.5 text-tomato-800">C 20%</span>
            </div>
            <button className="mt-3 w-full rounded-xl bg-soil-900 py-2 text-xs font-bold text-white">Make an offer</button>
          </motion.div>
        )
      })}
    </div>
  )
}

function Post({ onDone }) {
  const { addOffer } = useStore()
  const [f, setF] = useState({ name: 'Kolar Sauce Factory', city: 'Kolar', type: 'processor', A: '', B: '9', C: '7.5', capacityKg: 700 })
  const [sent, setSent] = useState(false)
  const submit = () => {
    const prices = {}
    for (const g of ['A', 'B', 'C']) if (f[g] !== '') prices[g] = +f[g]
    addOffer({ name: f.name, city: f.city, type: f.type, prices, capacityKg: +f.capacityKg, location: { lat: 13.14, lng: 78.13 } })
    setSent(true); setTimeout(onDone, 1200)
  }
  if (sent) return <Empty icon={CheckCircle2} title="Capacity posted!" body="Farmers’ rescue plans are being updated with your offer." />
  const inp = 'w-full rounded-xl bg-white px-3 py-2.5 text-sm shadow-sm outline-none focus:ring-2 focus:ring-violet-400'
  return (
    <div className="space-y-3">
      <div className="text-xs font-bold uppercase tracking-wide text-stone-500">Post today’s buying capacity</div>
      <input className={inp} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Business name" />
      <div className="grid grid-cols-2 gap-2">
        <input className={inp} value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} placeholder="City" />
        <select className={inp} value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
          {Object.entries(BUYER_TYPES).filter(([k]) => k !== 'mandi').map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </select>
      </div>
      <div className="text-xs font-semibold text-stone-500">Price you'll pay per kg (leave blank if not buying that grade)</div>
      <div className="grid grid-cols-3 gap-2">
        {['A', 'B', 'C'].map((g) => <label key={g} className="text-center text-[11px] font-bold">Grade {g}<input className={inp + ' mt-1 text-center'} value={f[g]} onChange={(e) => setF({ ...f, [g]: e.target.value })} placeholder="₹" /></label>)}
      </div>
      <label className="block text-xs font-semibold text-stone-500">Capacity today: {f.capacityKg} kg
        <input type="range" min={100} max={3000} step={100} value={f.capacityKg} onChange={(e) => setF({ ...f, capacityKg: e.target.value })} className="mt-2 w-full accent-violet-600" />
      </label>
      <motion.button whileTap={{ scale: 0.97 }} onClick={submit} className="w-full rounded-2xl bg-violet-700 py-3 font-bold text-white shadow-lg shadow-violet-700/30">Post capacity</motion.button>
    </div>
  )
}

function Empty({ icon: Icon, title, body }) {
  return (
    <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} className="pt-12 text-center">
      <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-violet-100"><Icon className="text-violet-700" /></div>
      <div className="mt-3 font-display font-bold">{title}</div>
      <p className="mt-1 px-6 text-sm text-stone-500">{body}</p>
    </motion.div>
  )
}
