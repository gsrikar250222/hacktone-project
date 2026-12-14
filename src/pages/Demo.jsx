import { motion } from 'framer-motion'
import { RotateCcw } from 'lucide-react'
import { FarmerPhone } from './FarmerApp'
import { BuyerPhone } from './BuyerApp'
import { Money, Reveal } from '../components/ui'
import { useStore } from '../lib/store'

// The pitch-day screen: both apps side by side, sharing one live state.
export default function Demo() {
  const { resetDemo, plan, events } = useStore()
  const script = [
    'Farmer: tap SOS → mic → Next',
    'Farmer: take photo → Find rescue plan',
    'Farmer: Accept plan (confetti 🎉)',
    'Buyer (Namma HoReCa): Loads → Cancel load',
    'Farmer phone re-plans automatically',
    'Buyer: Post tab → post new capacity → plan improves',
  ]
  return (
    <section className="mx-auto max-w-[1400px] px-6 pb-24 pt-28">
      <Reveal className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-sm font-semibold uppercase tracking-widest text-tomato-600">Live demo</div>
          <h1 className="mt-2 text-3xl font-extrabold tracking-tight sm:text-4xl">Two phones. One rescue. Real-time.</h1>
        </div>
        <div className="flex items-center gap-3">
          <div className="rounded-2xl bg-white px-4 py-2 shadow-sm">
            <div className="text-[11px] text-stone-500">Farmer earns now</div>
            <Money value={plan.net} className="font-display text-xl font-extrabold text-leaf-700" />
          </div>
          <button onClick={resetDemo} className="inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-semibold hover:border-stone-400"><RotateCcw size={15} /> Reset</button>
        </div>
      </Reveal>

      <div className="mt-10 grid items-start gap-10 xl:grid-cols-[auto_auto_1fr]">
        <FarmerPhone label="Farmer · Ramesh" />
        <BuyerPhone label="Buyer" />
        <div className="space-y-5">
          <div className="card p-6">
            <h3 className="font-bold">Presenter script</h3>
            <ol className="mt-4 space-y-3 text-sm">
              {script.map((s, i) => (
                <motion.li key={s} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.08 }} className="flex gap-3">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-tomato-500 text-xs font-bold text-white">{i + 1}</span>{s}
                </motion.li>
              ))}
            </ol>
          </div>
          <div className="card p-6">
            <h3 className="font-bold">Event log</h3>
            <div className="mt-3 space-y-2 text-sm">
              {events.length === 0 && <p className="text-stone-400">Waiting for the first action…</p>}
              {events.map((e) => <motion.div key={e.id} initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl bg-stone-50 px-3 py-2"><b>{e.title}</b> <span className="text-stone-500">— {e.body}</span></motion.div>)}
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
