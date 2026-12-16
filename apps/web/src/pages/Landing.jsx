import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion, useScroll, useTransform, useSpring } from 'framer-motion'
import { useRef } from 'react'
import {
  ArrowRight, Mic, Camera, Timer, Split, RefreshCw, Store, LineChart, LayoutDashboard,
  ShieldCheck, Siren, Sparkles, Truck, Factory, Users, TrendingDown, CheckCircle2, XCircle,
} from 'lucide-react'
import { CountUp, MediaSlot, Reveal, SplitText, Money } from '../components/ui'
import { FarmScene, FloatingProduce, Magnetic, TiltCard, FallingLeaves, Tomato, Carrot, Onion, Chilli, Mango, Brinjal, Banana, Leaf } from '../components/farm'
import { buildRescuePlan } from '../lib/engine'
import { BASELINE_PRICE, DEFAULT_LOT, INITIAL_BUYERS, fmt } from '../lib/data'

export default function Landing() {
  return (
    <>
      <Hero />
      <Marquee />
      <Problem />
      <CropShowcase />
      <OnTheGround />
      <PriceCrash />
      <Journey />
      <HowItWorks />
      <Features />
      <TryEngine />
      <ThreeUsers />
      <Compare />
      <FinalCTA />
    </>
  )
}

/* ───────────────────────── HERO ───────────────────────── */
function Hero() {
  const { scrollY } = useScroll()
  const y = useTransform(scrollY, [0, 600], [0, 120])
  const rotate = useTransform(scrollY, [0, 600], [0, -6])
  const bgY = useTransform(scrollY, [0, 800], [0, 160])
  const float = [
    { C: Tomato, size: 70, left: '6%', top: '74%', depth: 1.2 },
    { C: Carrot, size: 58, left: '46%', top: '16%', depth: 0.8, spin: 20 },
    { C: Onion, size: 52, left: '54%', top: '68%', depth: 1.5 },
    { C: Chilli, size: 56, left: '90%', top: '20%', depth: 1, spin: 25 },
    { C: Mango, size: 62, left: '92%', top: '70%', depth: 1.3 },
    { C: Brinjal, size: 48, left: '30%', top: '6%', depth: 0.6 },
  ]
  return (
    <section className="relative min-h-[100svh] overflow-hidden bg-soil-900 pb-24 pt-32 text-white sm:pt-40">
      {/* Realistic hero clip: /public/media/hero.mp4 (+ hero.jpg poster). Higgsfield or Runway, see apps/web/README.md.
          Until it exists the hand-built animated farm scene plays (vector, sharp at 4K). */}
      <motion.div style={{ y: bgY }} className="absolute inset-0">
        <MediaSlot
          src="/media/hero.mp4"
          eager
          overlay="bg-gradient-to-r from-soil-900/90 via-soil-900/50 to-soil-900/10"
          className="absolute inset-0"
          prompt="4K cinematic aerial dawn over tomato fields in Madanapalle, Andhra Pradesh; farmers loading red tomato crates into a small truck; golden hour light; slow drone push-in"
        >
          <FarmScene className="absolute inset-0 h-full w-full" />
        </MediaSlot>
      </motion.div>
      <FloatingProduce items={float} className="hidden md:block" />

      <div className="relative mx-auto grid max-w-7xl items-center gap-14 px-6 lg:grid-cols-[1.15fr_1fr]">
        <div>
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
            className="mb-6 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1.5 text-xs font-medium backdrop-blur">
            <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-leaf-400 opacity-75" /><span className="relative inline-flex h-2 w-2 rounded-full bg-leaf-400" /></span>
            Built first for Andhra Pradesh tomato farmers
          </motion.div>
          <h1 className="text-4xl font-extrabold leading-[1.05] tracking-tight drop-shadow-lg sm:text-6xl lg:text-7xl">
            <SplitText text="When a sale fails," />
            <br />
            <SplitText text="we rescue the harvest." delay={0.3} highlight={[2, 3]} />
          </h1>
          <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.9 }}
            className="mt-6 max-w-xl text-lg text-stone-200">
            Buyer cancelled? Price crashed? One tap on <b className="text-white">SOS</b>, speak in Telugu, snap a photo —
            our AI finds the buyers, splits the load and shows how much more you'll earn <i>after</i> transport costs.
          </motion.p>
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.1 }}
            className="mt-9 flex flex-wrap gap-3">
            <Magnetic>
              <Link to="/demo" className="group relative inline-flex items-center gap-2 overflow-hidden rounded-2xl bg-tomato-500 px-6 py-3.5 font-semibold shadow-xl shadow-tomato-600/40 transition hover:bg-tomato-400">
                <span className="absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent via-white/30 to-transparent transition duration-700 group-hover:translate-x-full" />
                <Tomato size={22} /> Watch a live rescue <ArrowRight size={18} className="transition group-hover:translate-x-1" />
              </Link>
            </Magnetic>
            <Magnetic>
              <Link to="/farmer" className="inline-flex items-center gap-2 rounded-2xl border border-white/25 bg-white/10 px-6 py-3.5 font-semibold backdrop-blur hover:bg-white/20">
                Open farmer app
              </Link>
            </Magnetic>
          </motion.div>
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.3 }}
            className="mt-10 flex flex-wrap gap-x-8 gap-y-3 text-sm text-stone-300">
            <span className="flex items-center gap-2"><CheckCircle2 size={16} className="text-leaf-400" /> Works in Telugu</span>
            <span className="flex items-center gap-2"><CheckCircle2 size={16} className="text-leaf-400" /> Net profit after costs</span>
            <span className="flex items-center gap-2"><CheckCircle2 size={16} className="text-leaf-400" /> Re-plans in seconds</span>
          </motion.div>
        </div>

        <motion.div style={{ y, rotate }} className="relative mx-auto w-full max-w-sm">
          <HeroCard />
        </motion.div>
      </div>
      <motion.div animate={{ y: [0, 8, 0] }} transition={{ duration: 2, repeat: Infinity }} className="absolute bottom-6 left-1/2 hidden -translate-x-1/2 flex-col items-center text-xs text-stone-300 md:flex">
        Scroll <span className="mt-1 h-8 w-5 rounded-full border-2 border-white/40 p-1"><motion.span animate={{ y: [0, 10, 0] }} transition={{ duration: 1.6, repeat: Infinity }} className="block h-1.5 w-1.5 rounded-full bg-white mx-auto" /></span>
      </motion.div>
    </section>
  )
}

function HeroCard() {
  return (
    <div className="relative">
      <motion.div initial={{ opacity: 0, y: 40, rotate: 4 }} animate={{ opacity: 1, y: 0, rotate: 2 }} transition={{ delay: 0.5, type: 'spring', bounce: 0.3 }}
        className="rounded-[2rem] border border-white/10 bg-white p-5 text-soil-900 shadow-2xl">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-stone-500">Rescue plan · HR-1041 · <span className="font-semibold text-sun-500">example (demo data)</span></div>
            <div className="font-display text-lg font-bold">1,000 kg tomatoes</div>
          </div>
          <span className="rounded-full bg-tomato-100 px-2.5 py-1 text-xs font-semibold text-tomato-700">⏱ 36h left</span>
        </div>
        <div className="mt-4 space-y-2.5">
          {[
            ['🍽️', 'Namma HoReCa · Bengaluru', '300 kg · A', '₹3,078'],
            ['🏭', 'Sri Balaji Pulp · Chittoor', '500 kg · B+C', '₹2,670'],
            ['🛒', 'FreshMart · Tirupati', '200 kg · A', '₹1,908'],
          ].map(([e, n, q, v], i) => (
            <motion.div key={n} initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.9 + i * 0.15 }}
              className="flex items-center gap-3 rounded-2xl bg-stone-50 p-3">
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-white text-lg shadow-sm">{e}</span>
              <div className="flex-1"><div className="text-sm font-semibold leading-tight">{n}</div><div className="text-xs text-stone-500">{q}</div></div>
              <div className="text-sm font-bold text-leaf-700">{v}</div>
            </motion.div>
          ))}
        </div>
        <div className="mt-4 grid grid-cols-2 gap-2">
          <div className="rounded-2xl bg-stone-100 p-3"><div className="text-[11px] text-stone-500">Local mandi</div><div className="font-bold text-stone-500 line-through">₹3,000</div></div>
          <div className="rounded-2xl bg-leaf-600 p-3 text-white"><div className="text-[11px] text-leaf-100">You earn</div><div className="font-display text-xl font-extrabold"><CountUp to={7656} prefix="₹" /></div></div>
        </div>
      </motion.div>

      <motion.div initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1, y: [0, -8, 0] }}
        transition={{ delay: 1.6, y: { duration: 4, repeat: Infinity, ease: 'easeInOut' } }}
        className="absolute -left-2 -top-6 rounded-2xl bg-tomato-500 px-4 py-2.5 text-sm font-semibold text-white shadow-xl sm:-left-16">
        🚨 Buyer cancelled
      </motion.div>
      <motion.div initial={{ opacity: 0, scale: 0.8 }} animate={{ opacity: 1, scale: 1, y: [0, 8, 0] }}
        transition={{ delay: 2, y: { duration: 5, repeat: Infinity, ease: 'easeInOut' } }}
        className="absolute -bottom-6 -right-2 rounded-2xl bg-white px-4 py-2.5 text-sm font-semibold text-soil-900 shadow-xl sm:-right-12">
        <span className="text-leaf-600">+₹4,656</span> recovered ✨
      </motion.div>
    </div>
  )
}

/* ───────────────────────── MARQUEE ───────────────────────── */
function Marquee() {
  const items = [[Tomato, 'Tomato'], [null, 'Madanapalle'], [Onion, 'Onion'], [null, 'Kurnool'], [Mango, 'Mango'], [null, 'Chittoor'], [Banana, 'Banana'], [null, 'Anantapur'], [Chilli, 'Chilli'], [null, 'Punganur'], [Carrot, 'Carrot'], [Brinjal, 'Brinjal']]
  return (
    <div className="relative overflow-hidden border-y border-stone-200 bg-white py-5">
      <div className="flex w-max animate-marquee items-center gap-10 whitespace-nowrap font-display text-xl font-bold text-stone-300">
        {[...items, ...items].map(([C, x], i) => (
          <span key={i} className="flex items-center gap-3">
            {C ? <motion.span whileHover={{ scale: 1.4, rotate: 15 }}><C size={40} /></motion.span> : null}
            <span className={C ? 'text-soil-900' : ''}>{x}</span>
            <Leaf size={16} className="ml-6 opacity-60" />
          </span>
        ))}
      </div>
    </div>
  )
}

/* ───────────────────────── PROBLEM ───────────────────────── */
function Problem() {
  const stats = [
    { to: 152790, prefix: '₹', suffix: ' cr', label: 'harvest & post-harvest losses a year in India', color: 'text-tomato-600' },
    { to: 419, prefix: '₹', suffix: ' cr', label: 'lost every single day, on average', color: 'text-sun-500' },
    { to: 12.36, suffix: '%', decimals: 2, label: 'of Andhra Pradesh tomatoes are lost', color: 'text-tomato-600' },
    { to: 1.93, suffix: ' cr t', decimals: 2, label: 'of fruit & vegetables lost a year', color: 'text-leaf-700' },
  ]
  return (
    <section className="mx-auto max-w-7xl px-6 py-24">
      <Reveal className="max-w-2xl">
        <div className="text-sm font-semibold uppercase tracking-widest text-tomato-600">The problem</div>
        <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">A good harvest shouldn't end in a loss.</h2>
        <p className="mt-4 text-lg text-stone-600">Farmers grow the crop perfectly — then lose it after harvest, when a buyer backs out, prices crash, or the truck never comes.</p>
      </Reveal>
      <div className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((s, i) => (
          <Reveal key={s.label} delay={i * 0.08}>
            <TiltCard className="card h-full p-6">
              <div className={`font-display text-4xl font-extrabold tracking-tight ${s.color}`}>
                <CountUp to={s.to} prefix={s.prefix} suffix={s.suffix} decimals={s.decimals} />
              </div>
              <p className="mt-3 text-sm text-stone-600">{s.label}</p>
            </TiltCard>
          </Reveal>
        ))}
      </div>
      <p className="mt-6 text-xs text-stone-400">Source: NABCONS 2022 study (2020–22), reported in Parliament (PIB, Dec 2025); AP crop rates from Lok Sabha / Rajya Sabha replies, Feb 2026. Daily figure is a calculated average.</p>
    </section>
  )
}

/* ───────────────────────── PRICE CRASH STORY ───────────────────────── */
function PriceCrash() {
  const bars = [10, 9, 8, 6, 5, 4, 3]
  return (
    <section className="bg-white py-24">
      <div className="mx-auto grid max-w-7xl items-center gap-14 px-6 lg:grid-cols-2">
        <Reveal>
          <div className="text-sm font-semibold uppercase tracking-widest text-tomato-600">Real story · Anantapur, AP · Mar 2026</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight">Tomato fell from ₹10 to just ₹3 per kg.</h2>
          <p className="mt-4 text-lg text-stone-600">
            One farmer had invested ₹8–10 lakh across 15 acres. Produce was left unsold. Meanwhile, processors, hotels and retailers
            a few hours away were still buying — nobody connected them in time.
          </p>
          <div className="mt-6 inline-flex items-center gap-2 rounded-2xl bg-tomato-50 px-4 py-3 font-semibold text-tomato-700">
            <TrendingDown size={20} /> −70% price crash
          </div>
          <p className="mt-3 text-xs text-stone-400">Reported by The New Indian Express, 4 Mar 2026.</p>
        </Reveal>
        <Reveal delay={0.1}>
          <div className="card p-8">
            <div className="flex items-baseline justify-between">
              <div className="font-semibold">Tomato price, ₹/kg</div>
              <div className="text-xs text-stone-400">illustrative daily trend</div>
            </div>
            <div className="mt-8 flex h-64 items-end gap-3">
              {bars.map((b, i) => (
                <div key={i} className="flex h-full flex-1 flex-col items-center justify-end gap-2">
                  <motion.div initial={{ opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true }} transition={{ delay: 0.3 + i * 0.12 }}
                    className="text-xs font-bold text-stone-500">₹{b}</motion.div>
                  <motion.div
                    initial={{ height: 0 }} whileInView={{ height: `${b * 10}%` }} viewport={{ once: true }}
                    transition={{ duration: 0.8, delay: i * 0.12, ease: 'easeOut' }}
                    className={`w-full rounded-t-xl ${i > 4 ? 'bg-tomato-500' : 'bg-leaf-400'}`} />
                  <div className="text-[11px] text-stone-400">D{i + 1}</div>
                </div>
              ))}
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}

/* ───────────────────────── HOW IT WORKS ───────────────────────── */
function HowItWorks() {
  const steps = [
    { icon: Siren, title: 'Farmer taps SOS', body: 'Says “1 tonne tomato, buyer cancelled” in Telugu. Voice becomes a form automatically.', color: 'bg-tomato-500' },
    { icon: Camera, title: 'AI checks quality', body: 'One photo → Grade A / B / C split, ripeness and hours left before spoilage.', color: 'bg-sun-500' },
    { icon: Split, title: 'DARE builds the plan', body: 'Splits the load across buyers to maximise money after transport + handling.', color: 'bg-leaf-600' },
    { icon: RefreshCw, title: 'Auto re-plan', body: 'A buyer cancels? A new plan is pushed to the farmer in seconds.', color: 'bg-sky-600' },
  ]
  return (
    <section id="how" className="relative overflow-hidden bg-soil-900 py-24 text-white">
      <div className="grid-bg absolute inset-0 opacity-40" />
      <div className="relative mx-auto max-w-7xl px-6">
        <Reveal className="mx-auto max-w-2xl text-center">
          <div className="text-sm font-semibold uppercase tracking-widest text-leaf-300">How it works</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">From panic to plan in under 2 minutes.</h2>
        </Reveal>
        <div className="relative mt-16 grid gap-6 md:grid-cols-4">
          <motion.div initial={{ scaleX: 0 }} whileInView={{ scaleX: 1 }} viewport={{ once: true }} transition={{ duration: 1.4, ease: 'easeInOut' }}
            className="absolute left-[12%] right-[12%] top-8 hidden h-0.5 origin-left bg-gradient-to-r from-tomato-500 via-sun-400 to-sky-500 md:block" />
          {steps.map((s, i) => (
            <Reveal key={s.title} delay={0.2 + i * 0.2} className="relative text-center">
              <motion.div whileHover={{ scale: 1.1, rotate: -6 }}
                className={`relative mx-auto grid h-16 w-16 place-items-center rounded-2xl ${s.color} shadow-xl`}>
                <s.icon size={28} />
                <span className="absolute -right-2 -top-2 grid h-6 w-6 place-items-center rounded-full bg-white text-xs font-bold text-soil-900">{i + 1}</span>
              </motion.div>
              <h3 className="mt-5 text-lg font-bold">{s.title}</h3>
              <p className="mt-2 text-sm text-stone-400">{s.body}</p>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ───────────────────────── FEATURES (bento) ───────────────────────── */
function Features() {
  const f = [
    { icon: Mic, title: 'Telugu voice SOS', body: 'No typing. Farmers speak; AI fills crop, quantity, place and reason.', span: 'lg:col-span-2', tone: 'from-tomato-50 to-white' },
    { icon: Camera, title: 'Photo quality grading', body: 'Grade A goes to retail, Grade C to processors — nothing wasted.', tone: 'from-sun-300/20 to-white' },
    { icon: Timer, title: 'Spoilage countdown', body: 'Buyers that can’t receive in time are filtered out automatically.', tone: 'from-sky-50 to-white' },
    { icon: Split, title: 'Split-buyer optimisation', body: 'Best mix of retailers, hotels, processors and cold storage for the highest net income.', span: 'lg:col-span-2', tone: 'from-leaf-50 to-white' },
    { icon: RefreshCw, title: 'Auto re-planning', body: 'Cancellations and truck failures trigger a fresh plan instantly.', tone: 'from-violet-50 to-white' },
    { icon: Store, title: 'Buyer surplus alerts', body: 'Buyers post daily capacity and get pinged about cheap nearby lots.', tone: 'from-amber-50 to-white' },
    { icon: LineChart, title: 'Live mandi prices', body: 'AGMARKNET prices with 7-day trends for every nearby market.', tone: 'from-emerald-50 to-white' },
    { icon: LayoutDashboard, title: 'FPO command centre', body: 'Every case, every buyer, money recovered — on one dashboard.', tone: 'from-stone-100 to-white' },
    { icon: ShieldCheck, title: 'Honest by design', body: 'No fake buyers or prices. If nothing works, it says “No feasible plan”.', span: 'lg:col-span-2', tone: 'from-leaf-50 to-white' },
  ]
  return (
    <section id="features" className="mx-auto max-w-7xl px-6 py-24">
      <Reveal className="max-w-2xl">
        <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">Features</div>
        <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">Everything a stuck harvest needs.</h2>
      </Reveal>
      <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {f.map((x, i) => (
          <Reveal key={x.title} delay={(i % 4) * 0.06} className={x.span ?? ''}>
            <TiltCard className={`card h-full bg-gradient-to-br ${x.tone} p-6`}>
              <div className="grid h-11 w-11 place-items-center rounded-xl bg-soil-900 text-white transition group-hover:rotate-[-8deg] group-hover:bg-tomato-500">
                <x.icon size={20} />
              </div>
              <h3 className="mt-5 text-lg font-bold">{x.title}</h3>
              <p className="mt-1.5 text-sm text-stone-600">{x.body}</p>
            </TiltCard>
          </Reveal>
        ))}
      </div>
    </section>
  )
}

/* ───────────────────────── TRY THE ENGINE ───────────────────────── */
function TryEngine() {
  const [qty, setQty] = useState(1000)
  const [hours, setHours] = useState(36)
  const [gradeA, setGradeA] = useState(50)
  const plan = useMemo(() => {
    const B = Math.min(30, 100 - gradeA)
    return buildRescuePlan({ ...DEFAULT_LOT, qtyKg: qty, hoursLeft: hours, gradeSplit: { A: gradeA, B, C: 100 - gradeA - B } }, INITIAL_BUYERS, BASELINE_PRICE)
  }, [qty, hours, gradeA])
  const max = Math.max(plan.net, plan.baseline, 1)

  return (
    <section className="bg-white py-24">
      <div className="mx-auto grid max-w-7xl gap-12 px-6 lg:grid-cols-2">
        <Reveal>
          <div className="text-sm font-semibold uppercase tracking-widest text-tomato-600">Try the engine</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight">Move the sliders. Watch the money.</h2>
          <p className="mt-4 text-stone-600">This is the real DARE engine running in your browser on demo buyers around Madanapalle.</p>
          <div className="mt-10 space-y-7">
            <Slider label="Quantity" value={qty} min={200} max={5000} step={100} onChange={setQty} display={`${qty.toLocaleString('en-IN')} kg`} />
            <Slider label="Hours before spoilage" value={hours} min={2} max={72} step={1} onChange={setHours} display={`${hours} h`} />
            <Slider label="Grade A share (AI photo check)" value={gradeA} min={0} max={100} step={5} onChange={setGradeA} display={`${gradeA}%`} />
          </div>
        </Reveal>
        <Reveal delay={0.1}>
          <div className="card bg-gradient-to-br from-soil-900 to-soil-700 p-7 text-white">
            <div className="space-y-5">
              <Bar label="Dump at local mandi" value={plan.baseline} max={max} color="bg-stone-400" />
              <Bar label="Harvest Rescue plan" value={plan.net} max={max} color="bg-gradient-to-r from-leaf-400 to-sun-400" />
            </div>
            <div className="mt-7 grid grid-cols-3 gap-3 text-center">
              <div className="rounded-2xl bg-white/10 p-3"><div className="text-xs text-stone-300">Extra money</div><div className="font-display text-xl font-extrabold text-leaf-300"><Money value={Math.max(plan.extra, 0)} /></div></div>
              <div className="rounded-2xl bg-white/10 p-3"><div className="text-xs text-stone-300">Buyers used</div><div className="font-display text-xl font-extrabold">{plan.lines.length}</div></div>
              <div className="rounded-2xl bg-white/10 p-3"><div className="text-xs text-stone-300">Unsold</div><div className="font-display text-xl font-extrabold">{plan.unallocated} kg</div></div>
            </div>
            <div className="mt-6 space-y-2">
              {plan.lines.map((l) => (
                <motion.div layout key={l.buyer.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                  className="flex items-center justify-between rounded-xl bg-white/5 px-3 py-2 text-sm">
                  <span>{l.buyer.name} <span className="text-stone-400">· {l.kg} kg</span></span>
                  <span className="font-semibold text-leaf-300">{fmt(l.net)}</span>
                </motion.div>
              ))}
              {plan.rejected.filter((r) => r.buyer.status !== 'cancelled').slice(0, 2).map((r) => (
                <div key={r.buyer.id} className="flex items-center gap-2 px-3 text-xs text-stone-400"><XCircle size={13} /> {r.buyer.name}: {r.reason}</div>
              ))}
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}

function Slider({ label, value, min, max, step, onChange, display }) {
  return (
    <label className="block">
      <div className="mb-2 flex justify-between text-sm"><span className="font-medium">{label}</span><span className="font-bold text-tomato-600">{display}</span></div>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(+e.target.value)}
        className="w-full accent-tomato-500" />
    </label>
  )
}

function Bar({ label, value, max, color }) {
  return (
    <div>
      <div className="mb-1.5 flex justify-between text-sm"><span className="text-stone-300">{label}</span><Money value={value} className="font-bold" /></div>
      <div className="h-4 overflow-hidden rounded-full bg-white/10">
        <motion.div className={`h-full rounded-full ${color}`} animate={{ width: `${(value / max) * 100}%` }} transition={{ type: 'spring', stiffness: 80, damping: 18 }} />
      </div>
    </div>
  )
}

/* ───────────────────────── THREE USERS ───────────────────────── */
function ThreeUsers() {
  const users = [
    { icon: Users, title: 'Farmers', body: 'Big SOS button, Telugu voice, photo grading, a clear “you earn ₹X” answer.', to: '/farmer', cta: 'Open farmer app', color: 'bg-tomato-500' },
    { icon: Factory, title: 'Buyers', body: 'Processors, hotels, retailers, cold storage post capacity and grab cheap surplus.', to: '/buyer', cta: 'Open buyer app', color: 'bg-violet-600' },
    { icon: Truck, title: 'FPOs', body: 'See every rescue live, manage buyers and track money recovered for members.', to: '/dashboard', cta: 'Open dashboard', color: 'bg-leaf-600' },
  ]
  return (
    <section className="mx-auto max-w-7xl px-6 py-24">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">One platform, three apps</div>
        <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">Both sides of the rescue, connected.</h2>
      </Reveal>
      <div className="mt-14 grid gap-5 md:grid-cols-3">
        {users.map((u, i) => (
          <Reveal key={u.title} delay={i * 0.1}>
            <Link to={u.to}>
              <motion.div whileHover={{ y: -8 }} className="card group h-full p-7">
                <div className={`grid h-12 w-12 place-items-center rounded-2xl ${u.color} text-white`}><u.icon size={22} /></div>
                <h3 className="mt-5 text-2xl font-bold">{u.title}</h3>
                <p className="mt-2 text-stone-600">{u.body}</p>
                <div className="mt-6 flex items-center gap-1.5 font-semibold text-tomato-600">{u.cta} <ArrowRight size={16} className="transition group-hover:translate-x-1" /></div>
              </motion.div>
            </Link>
          </Reveal>
        ))}
      </div>
    </section>
  )
}

/* ───────────────────────── COMPARE ───────────────────────── */
function Compare() {
  const rows = [
    ['Helps after a sale fails', false, false, true],
    ['Splits one lot across many buyers', false, false, true],
    ['Net profit after transport costs', false, false, true],
    ['Auto re-plans on cancellation', false, false, true],
    ['Telugu voice for farmers', false, false, true],
    ['Price discovery & trading', true, true, '↔ uses it'],
  ]
  return (
    <section className="bg-white py-24">
      <div className="mx-auto max-w-5xl px-6">
        <Reveal className="text-center">
          <div className="text-sm font-semibold uppercase tracking-widest text-tomato-600">Where we fit</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight">The gap isn't discovery. It's recovery.</h2>
          <p className="mx-auto mt-4 max-w-2xl text-stone-600">We don't replace e-NAM or marketplaces — we plug into them as the rescue layer.</p>
        </Reveal>
        <Reveal delay={0.1}>
          <div className="card mt-12 overflow-hidden">
            <div className="grid grid-cols-[1.6fr_1fr_1fr_1fr] bg-stone-50 px-5 py-4 text-sm font-semibold">
              <span /> <span className="text-center">e-NAM</span><span className="text-center">Marketplaces</span><span className="text-center text-tomato-600">Harvest Rescue</span>
            </div>
            {rows.map(([label, ...vals], i) => (
              <motion.div key={label} initial={{ opacity: 0, x: -10 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.06 }}
                className="grid grid-cols-[1.6fr_1fr_1fr_1fr] items-center border-t border-stone-100 px-5 py-3.5 text-sm">
                <span className="font-medium">{label}</span>
                {vals.map((v, j) => (
                  <span key={j} className="flex justify-center">
                    {v === true ? <CheckCircle2 className="text-leaf-600" size={20} /> : v === false ? <XCircle className="text-stone-300" size={20} /> : <span className="text-xs font-semibold text-stone-500">{v}</span>}
                  </span>
                ))}
              </motion.div>
            ))}
          </div>
        </Reveal>
      </div>
    </section>
  )
}

/* ───────────────────────── CTA ───────────────────────── */
function FinalCTA() {
  return (
    <section className="px-6 py-24">
      <Reveal>
        <div className="relative mx-auto max-w-6xl overflow-hidden rounded-[2.5rem] bg-gradient-to-br from-tomato-600 via-tomato-500 to-sun-500 px-8 py-16 text-center text-white sm:px-16">
          <FallingLeaves count={14} />
          <motion.div animate={{ rotate: 360 }} transition={{ duration: 40, repeat: Infinity, ease: 'linear' }}
            className="absolute -right-16 -top-16 opacity-25"><Tomato size={260} /></motion.div>
          <motion.div animate={{ y: [0, -14, 0], rotate: [0, -10, 0] }} transition={{ duration: 6, repeat: Infinity }}
            className="absolute -bottom-6 left-6 opacity-30"><Carrot size={160} /></motion.div>
          <Sparkles className="mx-auto" />
          <h2 className="mx-auto mt-4 max-w-3xl text-4xl font-extrabold tracking-tight sm:text-5xl">A farmer spends months growing food. Let's not lose it in one bad day.</h2>
          <div className="mt-9 flex flex-wrap justify-center gap-3">
            <Link to="/demo" className="rounded-2xl bg-white px-6 py-3.5 font-semibold text-tomato-600 shadow-lg hover:bg-stone-50">Watch a live rescue</Link>
            <Link to="/dashboard" className="rounded-2xl border border-white/40 px-6 py-3.5 font-semibold hover:bg-white/10">See the FPO dashboard</Link>
          </div>
          <div className="mt-6 text-sm text-white/80">Save food · Protect farmers · Recover value</div>
        </div>
      </Reveal>
    </section>
  )
}

/* ───────────────────────── CROP SHOWCASE ───────────────────────── */
function CropShowcase() {
  const crops = [
    { C: Tomato, name: 'Tomato', rate: 12.36, note: 'AP loss rate · first priority', tone: 'from-tomato-100 to-tomato-50', bar: 'bg-tomato-500' },
    { C: Banana, name: 'Banana', rate: 9.33, note: 'AP loss rate', tone: 'from-yellow-100 to-yellow-50', bar: 'bg-yellow-400' },
    { C: Mango, name: 'Mango', rate: 7.90, note: 'AP loss rate', tone: 'from-amber-100 to-orange-50', bar: 'bg-amber-500' },
    { C: Onion, name: 'Onion', rate: 7.26, note: 'India loss rate', tone: 'from-fuchsia-100 to-fuchsia-50', bar: 'bg-fuchsia-600' },
    { C: Chilli, name: 'Chilli', rate: 7.06, note: 'AP loss rate', tone: 'from-red-100 to-red-50', bar: 'bg-red-600' },
  ]
  return (
    <section className="relative overflow-hidden bg-gradient-to-b from-[#f6f8f4] to-white py-24">
      <div className="mx-auto max-w-7xl px-6">
        <Reveal className="max-w-2xl">
          <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">What we rescue</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">Perishable crops lose the most, fastest.</h2>
          <p className="mt-4 text-lg text-stone-600">Share of harvest lost after it leaves the plant. We start with tomatoes — the highest in Andhra Pradesh.</p>
        </Reveal>
        <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
          {crops.map((c, i) => (
            <Reveal key={c.name} delay={i * 0.08}>
              <TiltCard max={14} className={`card h-full overflow-hidden bg-gradient-to-b ${c.tone} p-5`}>
                <motion.div whileHover={{ scale: 1.15, rotate: -12 }} animate={{ y: [0, -8, 0] }} transition={{ y: { duration: 3 + i * 0.4, repeat: Infinity, ease: 'easeInOut' } }}
                  className="mx-auto w-fit drop-shadow-xl"><c.C size={110} /></motion.div>
                <div className="mt-4 font-display text-xl font-extrabold">{c.name}</div>
                <div className="mt-1 font-display text-3xl font-extrabold text-soil-900"><CountUp to={c.rate} decimals={2} suffix="%" /></div>
                <div className="mt-2 h-2 overflow-hidden rounded-full bg-white">
                  <motion.div className={`h-full rounded-full ${c.bar}`} initial={{ width: 0 }} whileInView={{ width: `${(c.rate / 12.36) * 100}%` }} viewport={{ once: true }} transition={{ duration: 1.2, delay: 0.2 + i * 0.1 }} />
                </div>
                <div className="mt-2 text-xs text-stone-500">{c.note}</div>
              </TiltCard>
            </Reveal>
          ))}
        </div>
        <p className="mt-6 text-xs text-stone-400">Source: NABCONS 2022 study via Lok Sabha reply (12 Feb 2026) and Rajya Sabha Q. 1676 (13 Feb 2026). Historical estimates.</p>
      </div>
    </section>
  )
}

/* ───────────────────────── JOURNEY (scroll-driven truck) ───────────────────────── */
const ROAD = 'M20 160 C 200 40, 320 190, 500 110 S 800 30, 980 130'

function Journey() {
  const ref = useRef(null)
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start end', 'end start'] })
  const p = useSpring(useTransform(scrollYProgress, [0.15, 0.75], [0, 1], { clamp: true }), { stiffness: 80, damping: 20 })
  const pathRef = useRef(null)
  const [, setReady] = useState(false)
  useEffect(() => { setReady(true) }, [])
  const ptAt = (v) => {
    const el = pathRef.current
    if (!el) return { x: v * 1000, y: 110 }
    return el.getPointAtLength(v * el.getTotalLength())
  }
  const tx = useTransform(p, (v) => ptAt(v).x)
  const ty = useTransform(p, (v) => ptAt(v).y)
  const stops = [
    { C: Tomato, t: 'Farm', d: 'Stuck lot: 1,000 kg', at: 0 },
    { C: Leaf, t: 'AI check', d: 'A 50% · B 30% · C 20%', at: 0.25 },
    { C: Carrot, t: 'Plan', d: '3 buyers · +₹4,656', at: 0.5 },
    { C: Onion, t: 'Trucks', d: 'Pickup 6:30 AM', at: 0.75 },
    { C: Mango, t: 'Paid', d: '₹7,656 to farmer (example)', at: 1 },
  ]
  return (
    <section ref={ref} className="relative overflow-hidden bg-gradient-to-b from-sky-100 via-[#eaf6e6] to-leaf-100 py-28">
      <div className="mx-auto max-w-7xl px-6">
        <Reveal className="mx-auto max-w-2xl text-center">
          <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">Field to buyer</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">Scroll to drive the rescue.</h2>
        </Reveal>
        <div className="relative mt-14">
          <svg viewBox="0 0 1000 220" className="w-full overflow-visible">
            <path ref={pathRef} d={ROAD} stroke="#c7b28c" strokeWidth="30" fill="none" strokeLinecap="round" />
            <path d={ROAD} stroke="#f6efe0" strokeWidth="3" strokeDasharray="18 16" fill="none" />
            <motion.path d={ROAD} stroke="#4cb56f" strokeWidth="8" fill="none" strokeLinecap="round" style={{ pathLength: p }} />
            {stops.map((s) => { const pt = ptAt(s.at); return <circle key={s.t} cx={pt.x} cy={pt.y} r="10" fill="#fff" stroke="#2a9853" strokeWidth="4" /> })}
            <motion.g style={{ x: tx, y: ty }}><TruckIcon /></motion.g>
          </svg>
          <div className="relative mt-6 h-36">
            {stops.map((s, i) => <StopBadge key={s.t} s={s} i={i} p={p} left={ptAt(s.at).x / 10} />)}
          </div>
        </div>
      </div>
    </section>
  )
}

function StopBadge({ s, p, left }) {
  const on = useTransform(p, (v) => (v >= s.at - 0.02 ? 1 : 0.35))
  const scale = useTransform(p, (v) => (v >= s.at - 0.02 ? 1 : 0.85))
  return (
    <motion.div style={{ opacity: on, scale, left: `${left}%` }} className="absolute top-0 flex w-32 -translate-x-1/2 flex-col items-center text-center sm:w-40">
      <div className="grid h-16 w-16 place-items-center rounded-2xl bg-white shadow-lg"><s.C size={40} /></div>
      <div className="mt-2 font-display font-bold">{s.t}</div>
      <div className="text-xs text-stone-600">{s.d}</div>
    </motion.div>
  )
}

function TruckIcon() {
  return (
    <g transform="translate(-62 -58)">
      <rect x="0" y="16" width="86" height="30" rx="4" fill="#f6efe0" stroke="#d6d3d1" />
      {[4, 30, 56].map((x) => <g key={x}><rect x={x} y="4" width="24" height="14" rx="2" fill="#8b5a2b" /><circle cx={x + 7} cy="6" r="4.5" fill="#f4432a" /><circle cx={x + 16} cy="5" r="4.5" fill="#ff6a4a" /></g>)}
      <path d="M86 22 h22 l14 14 v10 h-36z" fill="#2a9853" /><rect x="92" y="26" width="14" height="9" rx="2" fill="#bfe9ff" />
      <circle cx="22" cy="48" r="8" fill="#1c1917" /><circle cx="104" cy="48" r="8" fill="#1c1917" />
    </g>
  )
}

/* ───────────────────────── ON THE GROUND (Runway videos) ───────────────────────── */
function OnTheGround() {
  const clips = [
    { src: '/media/harvest.mp4', title: 'Picked at dawn', body: 'Months of work, ready in one morning.', C: Tomato, tone: 'from-tomato-600 to-tomato-800', span: 'lg:col-span-2 lg:row-span-2' },
    { src: '/media/mandi.mp4', title: 'At the mandi', body: 'When prices crash, crates wait.', C: Onion, tone: 'from-fuchsia-700 to-violet-900' },
    { src: '/media/sorting.mp4', title: 'Graded & sorted', body: 'Every grade has a buyer.', C: Carrot, tone: 'from-amber-600 to-orange-800' },
    { src: '/media/produce.mp4', title: 'Food, not waste', body: 'Rescued produce reaches plates.', C: Mango, tone: 'from-leaf-600 to-leaf-900', span: 'lg:col-span-2' },
  ]
  return (
    <section className="bg-soil-900 py-24 text-white">
      <div className="mx-auto max-w-7xl px-6">
        <Reveal className="max-w-2xl">
          <div className="text-sm font-semibold uppercase tracking-widest text-leaf-300">On the ground</div>
          <h2 className="mt-3 text-4xl font-extrabold tracking-tight sm:text-5xl">Real fields. Real food. Real stakes.</h2>
        </Reveal>
        <div className="mt-12 grid auto-rows-[220px] gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {clips.map((c, i) => (
            <Reveal key={c.src} delay={i * 0.08} className={c.span ?? ''}>
              <motion.div whileHover={{ scale: 1.02 }} className="group relative h-full overflow-hidden rounded-3xl">
                <MediaSlot src={c.src} className="absolute inset-0" overlay="bg-gradient-to-t from-black/70 via-black/10 to-transparent">
                  <div className={`absolute inset-0 bg-gradient-to-br ${c.tone}`}>
                    <motion.div animate={{ y: [0, -12, 0], rotate: [0, 8, 0] }} transition={{ duration: 5 + i, repeat: Infinity }} className="absolute right-6 top-6 opacity-90 drop-shadow-2xl">
                      <c.C size={i === 0 ? 180 : 110} />
                    </motion.div>
                    <div className="absolute inset-0 bg-gradient-to-t from-black/50 to-transparent" />
                  </div>
                </MediaSlot>
                <div className="absolute bottom-0 left-0 p-6">
                  <div className="font-display text-2xl font-extrabold">{c.title}</div>
                  <div className="mt-1 text-sm text-stone-200">{c.body}</div>
                </div>
              </motion.div>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  )
}
