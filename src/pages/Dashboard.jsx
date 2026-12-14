import { motion, AnimatePresence } from 'framer-motion'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { IndianRupee, Package, Activity, Store, Bell, AlertTriangle, CheckCircle2, PlusCircle } from 'lucide-react'
import { CountUp, Reveal } from '../components/ui'
import { useStore } from '../lib/store'
import { BUYER_TYPES, PLACES, WEEKLY_RECOVERY, fmt } from '../lib/data'

export default function Dashboard() {
  const { cases, buyers, plan, events } = useStore()
  const rescued = cases.filter((c) => c.recovered > 0)
  const recovered = rescued.reduce((s, c) => s + c.recovered, 0)
  const extra = rescued.reduce((s, c) => s + (c.recovered - c.baseline), 0)
  const kg = rescued.reduce((s, c) => s + c.kg, 0)

  const kpis = [
    { icon: IndianRupee, label: 'Paid to farmers (net)', value: recovered, prefix: '₹', tone: 'bg-leaf-600' },
    { icon: Activity, label: 'Extra vs mandi dumping', value: extra, prefix: '₹', tone: 'bg-tomato-500' },
    { icon: Package, label: 'Produce rescued', value: kg, suffix: ' kg', tone: 'bg-sun-500' },
    { icon: Store, label: 'Active buyers', value: buyers.filter((b) => b.status !== 'cancelled' && b.type !== 'mandi').length, tone: 'bg-violet-600' },
  ]

  return (
    <section className="mx-auto max-w-7xl px-6 pb-24 pt-28">
      <Reveal className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">FPO dashboard · web</div>
          <h1 className="mt-2 text-3xl font-extrabold tracking-tight sm:text-4xl">Madanapalle Tomato Growers FPO</h1>
        </div>
        <div className="flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-xs font-semibold shadow-sm">
          <span className="relative flex h-2 w-2"><span className="absolute h-full w-full animate-ping rounded-full bg-leaf-500 opacity-70" /><span className="relative h-2 w-2 rounded-full bg-leaf-500" /></span> Live · demo data
        </div>
      </Reveal>

      <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map((k, i) => (
          <Reveal key={k.label} delay={i * 0.06}>
            <motion.div whileHover={{ y: -4 }} className="card p-5">
              <div className={`grid h-10 w-10 place-items-center rounded-xl ${k.tone} text-white`}><k.icon size={18} /></div>
              <div className="mt-4 font-display text-3xl font-extrabold"><CountUp to={k.value} prefix={k.prefix} suffix={k.suffix} /></div>
              <div className="mt-1 text-sm text-stone-500">{k.label}</div>
            </motion.div>
          </Reveal>
        ))}
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <Reveal>
          <div className="card h-full p-6">
            <div className="flex items-baseline justify-between"><h3 className="font-bold">Farmer income this week (₹ thousand)</h3><span className="text-xs text-stone-400">demo</span></div>
            <div className="mt-2 flex gap-4 text-xs"><span className="flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-full bg-leaf-500" /> With rescue</span><span className="flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-full bg-stone-400" /> Mandi dumping</span></div>
            <div className="mt-4 h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={WEEKLY_RECOVERY} margin={{ left: -20, right: 8 }}>
                  <defs>
                    <linearGradient id="gR" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#2a9853" stopOpacity={0.35} /><stop offset="100%" stopColor="#2a9853" stopOpacity={0} /></linearGradient>
                  </defs>
                  <CartesianGrid vertical={false} stroke="#eee" />
                  <XAxis dataKey="day" tickLine={false} axisLine={false} fontSize={12} />
                  <YAxis tickLine={false} axisLine={false} fontSize={12} />
                  <Tooltip contentStyle={{ borderRadius: 12, border: 'none', boxShadow: '0 8px 24px rgba(0,0,0,.08)' }} />
                  <Area type="monotone" dataKey="rescued" name="With rescue" stroke="#2a9853" strokeWidth={2.5} fill="url(#gR)" animationDuration={1400} />
                  <Area type="monotone" dataKey="baseline" name="Mandi dumping" stroke="#a8a29e" strokeWidth={2} fill="transparent" strokeDasharray="4 4" animationDuration={1400} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
        </Reveal>
        <Reveal delay={0.08}><RescueMap plan={plan} buyers={buyers} /></Reveal>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <Reveal>
          <div className="card overflow-hidden">
            <div className="flex items-center justify-between p-5"><h3 className="font-bold">Rescue cases</h3><span className="text-xs text-stone-400">{cases.length} total</span></div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="bg-stone-50 text-left text-xs uppercase tracking-wide text-stone-500">
                  <tr>{['Case', 'Farmer', 'Crop', 'Qty', 'Reason', 'Status', 'Net to farmer'].map((h) => <th key={h} className="px-5 py-3 font-semibold">{h}</th>)}</tr>
                </thead>
                <tbody>
                  {cases.map((c, i) => (
                    <motion.tr key={c.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.04 }} className="border-t border-stone-100">
                      <td className="px-5 py-3 font-mono text-xs">{c.id}</td>
                      <td className="px-5 py-3"><div className="font-semibold">{c.farmer}</div><div className="text-xs text-stone-500">{c.village}</div></td>
                      <td className="px-5 py-3">{c.crop}</td>
                      <td className="px-5 py-3">{c.kg.toLocaleString('en-IN')} kg</td>
                      <td className="px-5 py-3 text-stone-600">{c.reason}</td>
                      <td className="px-5 py-3"><Status s={c.status} /></td>
                      <td className="px-5 py-3 font-semibold">
                        {c.recovered ? <>{fmt(c.recovered)} <span className="text-xs font-medium text-leaf-700">+{fmt(c.recovered - c.baseline)}</span></> : <span className="text-stone-400">—</span>}
                      </td>
                    </motion.tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </Reveal>
        <Reveal delay={0.08}>
          <div className="card h-full p-5">
            <h3 className="flex items-center gap-2 font-bold"><Bell size={16} /> Live activity</h3>
            <div className="mt-4 space-y-2.5">
              <AnimatePresence initial={false}>
                {events.length === 0 && <p className="text-sm text-stone-400">No events yet. Accept a plan, cancel a load or post capacity from the apps — events appear here live.</p>}
                {events.map((e) => (
                  <motion.div key={e.id} layout initial={{ opacity: 0, x: 30 }} animate={{ opacity: 1, x: 0 }} className="flex gap-3 rounded-2xl bg-stone-50 p-3">
                    <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg text-white ${e.kind === 'cancel' ? 'bg-tomato-500' : e.kind === 'offer' ? 'bg-violet-600' : 'bg-leaf-600'}`}>
                      {e.kind === 'cancel' ? <AlertTriangle size={15} /> : e.kind === 'offer' ? <PlusCircle size={15} /> : <CheckCircle2 size={15} />}
                    </span>
                    <div><div className="text-sm font-semibold">{e.title}</div><div className="text-xs text-stone-500">{e.body}</div></div>
                  </motion.div>
                ))}
              </AnimatePresence>
            </div>
            <h3 className="mt-6 font-bold">Buyer network</h3>
            <div className="mt-3 space-y-2">
              {buyers.filter((b) => b.type !== 'mandi').map((b) => (
                <div key={b.id} className={`flex items-center justify-between text-sm ${b.status === 'cancelled' ? 'opacity-40 line-through' : ''}`}>
                  <span>{BUYER_TYPES[b.type].emoji} {b.name}</span><span className="text-xs text-stone-500">{b.capacityKg.toLocaleString('en-IN')} kg</span>
                </div>
              ))}
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}

function Status({ s }) {
  const map = {
    Live: 'bg-tomato-100 text-tomato-700', Rescued: 'bg-leaf-100 text-leaf-800',
    'In transit': 'bg-sky-100 text-sky-800', 'No feasible plan': 'bg-stone-200 text-stone-600',
  }
  return <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold ${map[s]}`}>{s === 'Live' && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-tomato-500" />}{s}</span>
}

/* Schematic map: projects lat/lng into an SVG and draws animated truck routes for the live plan */
function RescueMap({ plan, buyers }) {
  const W = 360, H = 300
  const box = { minLat: 12.8, maxLat: 16.0, minLng: 77.3, maxLng: 80.0 }
  const p = ({ lat, lng }) => [((lng - box.minLng) / (box.maxLng - box.minLng)) * W, H - ((lat - box.minLat) / (box.maxLat - box.minLat)) * H]
  const [fx, fy] = p(PLACES.Madanapalle)
  const used = new Set(plan.lines.map((l) => l.buyer.id))
  return (
    <div className="card h-full overflow-hidden p-6">
      <div className="flex items-baseline justify-between"><h3 className="font-bold">Live rescue routes · HR-1041</h3><span className="text-xs text-stone-400">schematic</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-3 w-full rounded-2xl bg-gradient-to-br from-leaf-50 to-sky-50">
        {Array.from({ length: 8 }).map((_, i) => <line key={i} x1={(i * W) / 8} y1={0} x2={(i * W) / 8} y2={H} stroke="#e7efe9" />)}
        {Array.from({ length: 7 }).map((_, i) => <line key={'h' + i} x1={0} y1={(i * H) / 7} x2={W} y2={(i * H) / 7} stroke="#e7efe9" />)}
        <AnimatePresence>
          {plan.lines.map((l, i) => {
            const [bx, by] = p(l.buyer.location)
            return (
              <motion.path key={l.buyer.id} d={`M${fx},${fy} Q${(fx + bx) / 2},${Math.min(fy, by) - 40} ${bx},${by}`}
                fill="none" stroke="#2a9853" strokeWidth="2.5" strokeDasharray="6 5"
                initial={{ pathLength: 0, opacity: 0 }} animate={{ pathLength: 1, opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 1.1, delay: i * 0.2 }} />
            )
          })}
        </AnimatePresence>
        {buyers.filter((b) => b.type !== 'mandi').map((b) => {
          const [x, y] = p(b.location)
          const on = used.has(b.id)
          return (
            <g key={b.id}>
              <circle cx={x} cy={y} r={on ? 9 : 6} fill={b.status === 'cancelled' ? '#d6d3d1' : on ? '#2a9853' : '#a78bfa'} stroke="white" strokeWidth="2" />
              <text x={x + 11} y={y + 4} fontSize="10" fill="#44403c" fontWeight="600">{b.city}</text>
            </g>
          )
        })}
        <circle cx={fx} cy={fy} r="16" fill="#f4432a" opacity=".2"><animate attributeName="r" values="10;22;10" dur="2s" repeatCount="indefinite" /></circle>
        <circle cx={fx} cy={fy} r="9" fill="#f4432a" stroke="white" strokeWidth="2" />
        <text x={fx + 12} y={fy - 8} fontSize="11" fill="#bb2213" fontWeight="700">Madanapalle (farm)</text>
      </svg>
      <div className="mt-3 flex flex-wrap gap-3 text-xs text-stone-500">
        <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-full bg-tomato-500" /> Stuck lot</span>
        <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-full bg-leaf-600" /> In plan</span>
        <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-full bg-violet-400" /> Other buyer</span>
        <span className="flex items-center gap-1"><i className="h-2.5 w-2.5 rounded-full bg-stone-300" /> Cancelled</span>
      </div>
    </div>
  )
}
