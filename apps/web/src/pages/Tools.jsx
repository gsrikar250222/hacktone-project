import { useMemo, useState } from 'react'
import { Calculator, Droplets, Flame, FlaskConical, Scale, Snowflake, Truck } from 'lucide-react'
import { useLang } from '../lib/lang'
import {
  CROP_NAMES, EFFICIENCY, STAGES, breakEven, compareMarkets, dayOfYear, doseForCrop, fertilizerPlan, harvestByHeat,
  irrigationPlan, shelfLifeDays,
} from '../lib/agromath'
import { Field, Page, Panel, field } from '../components/portal'

/* Farm tools: maths and physics computed on the phone, no internet service needed after the page loads. */

const H = {
  en: { eyebrow: 'Farm tools', title: 'Do the maths before you spend', sub: 'Water, harvest day, shelf life, which mandi, fertilizer and break-even. Worked out on your phone from standard farm science: no account, no internet service. These are estimates: use them to plan, and check with your FPO.',
    water: 'How much water today', heat: 'When will it be ready', shelf: 'How long will it keep', market: 'Which mandi pays more after transport', fert: 'Fertilizer: how many bags', money: 'Break-even and profit' },
  te: { eyebrow: 'వ్యవసాయ పరికరాలు', title: 'ఖర్చు పెట్టే ముందు లెక్క వేయండి', sub: 'నీరు, కోత రోజు, నిల్వ కాలం, ఏ మండి, ఎరువులు, లాభ-నష్టం. ప్రామాణిక వ్యవసాయ శాస్త్రంతో మీ ఫోన్‌లోనే లెక్కిస్తుంది. ఇవి అంచనాలు: ప్లాన్ చేయడానికి వాడండి, మీ FPOతో సరిచూసుకోండి.',
    water: 'ఈ రోజు ఎంత నీరు', heat: 'పంట ఎప్పుడు సిద్ధం', shelf: 'ఎంత కాలం నిల్వ ఉంటుంది', market: 'రవాణా తర్వాత ఏ మండి ఎక్కువ ఇస్తుంది', fert: 'ఎరువులు: ఎన్ని బస్తాలు', money: 'లాభ-నష్టం' },
}

const num = (v, d = 0) => (v === '' || v == null || Number.isNaN(Number(v)) ? d : Number(v))
const inr = (n) => '₹' + Math.round(n).toLocaleString('en-IN')

function useForm(init) {
  const [f, setF] = useState(init)
  const bind = (k, type = 'number') => ({
    value: f[k], onChange: (e) => setF((x) => ({ ...x, [k]: e.target.value })), className: field,
    ...(type === 'number' ? { type: 'number', inputMode: 'decimal', step: 'any' } : {}),
  })
  return [f, bind, setF]
}

function CropSelect(props) {
  return <select {...props}>{CROP_NAMES.map((c) => <option key={c}>{c}</option>)}</select>
}

function Result({ children }) {
  return <div className="mt-4 rounded-2xl bg-leaf-50 p-4 text-sm text-leaf-900" role="status">{children}</div>
}

export default function Tools() {
  const { lang } = useLang()
  const t = H[lang] || H.en
  return (
    <Page eyebrow={t.eyebrow} title={t.title} sub={t.sub}>
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={t.water} right={<Droplets size={18} className="text-sky-600" />}><Water /></Panel>
        <Panel title={t.heat} right={<Flame size={18} className="text-tomato-500" />}><Heat /></Panel>
        <Panel title={t.shelf} right={<Snowflake size={18} className="text-sky-600" />}><Shelf /></Panel>
        <Panel title={t.market} right={<Truck size={18} className="text-leaf-600" />}><Market /></Panel>
        <Panel title={t.fert} right={<FlaskConical size={18} className="text-violet-600" />}><Fertilizer /></Panel>
        <Panel title={t.money} right={<Scale size={18} className="text-sun-500" />}><Money /></Panel>
      </div>
      <p className="mt-6 flex items-start gap-2 text-xs text-stone-500"><Calculator size={14} className="mt-0.5 shrink-0" />
        Methods: FAO-56 (Hargreaves ET0 and crop coefficients), growing degree days, the Q10 temperature rule for shelf life, fertilizer grades Urea 46-0-0 / DAP 18-46-0 / MOP 0-0-60. Truck rates, fertilizer prices and crop values are typical defaults: change them to yours.</p>
    </Page>
  )
}

function Water() {
  const [f, bind, setF] = useForm({ crop: 'Tomato', stage: 'mid', tmax: 32, tmin: 20, rain: 0, acres: 1, method: 'drip', pump: 10000, lat: 13.5 })
  const [geo, setGeo] = useState('')
  const r = useMemo(() => irrigationPlan({ crop: f.crop, stage: f.stage, tmax: num(f.tmax), tmin: num(f.tmin), latDeg: num(f.lat, 13.5),
    doy: dayOfYear(), rainMm: num(f.rain), acres: num(f.acres, 1), method: f.method, pumpLph: num(f.pump) }), [f])
  const locate = () => navigator.geolocation?.getCurrentPosition(
    (p) => { setF((x) => ({ ...x, lat: p.coords.latitude.toFixed(2) })); setGeo('') }, () => setGeo('Location not shared; using the latitude above.'))
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Field label="Crop"><CropSelect {...bind('crop', 'text')} /></Field>
        <Field label="Stage"><select {...bind('stage', 'text')}>{STAGES.map((s) => <option key={s} value={s}>{s === 'mid' ? 'flowering / fruiting' : s === 'initial' ? 'just planted' : 'ripening'}</option>)}</select></Field>
        <Field label="Method"><select {...bind('method', 'text')}>{Object.keys(EFFICIENCY).map((m) => <option key={m}>{m}</option>)}</select></Field>
        <Field label="Max °C today"><input {...bind('tmax')} /></Field>
        <Field label="Min °C today"><input {...bind('tmin')} /></Field>
        <Field label="Rain (mm)"><input {...bind('rain')} /></Field>
        <Field label="Acres"><input {...bind('acres')} /></Field>
        <Field label="Pump (litres/hour)"><input {...bind('pump')} /></Field>
        <Field label="Latitude" hint={geo}><div className="flex gap-1"><input {...bind('lat')} /><button type="button" onClick={locate} className="rounded-lg bg-stone-100 px-2 text-xs">GPS</button></div></Field>
      </div>
      <Result>
        Crop uses <b>{r.etc} mm</b> today (ET0 {r.et0} mm × Kc {r.kc}). Give <b>{r.litres.toLocaleString('en-IN')} litres</b>
        {' '}({r.grossMm} mm with {f.method})
        {r.pumpHours != null && <>: run the pump about <b>{r.pumpHours} hours</b></>}.
        {r.netMm === 0 && ' Rain covers today’s need: skip irrigation.'}
      </Result>
    </>
  )
}

function Heat() {
  const [f, bind] = useForm({ crop: 'Tomato', days: 50, tmax: 31, tmin: 19 })
  const r = useMemo(() => {
    const first = harvestByHeat({ crop: f.crop, gddSoFar: 0, tmax: num(f.tmax), tmin: num(f.tmin) })
    return harvestByHeat({ crop: f.crop, gddSoFar: first.perDay * num(f.days), tmax: num(f.tmax), tmin: num(f.tmin) })
  }, [f])
  const [today] = useState(() => Date.now())
  const date = r.days != null ? new Date(today + r.days * 86400000).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : null
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Crop"><CropSelect {...bind('crop', 'text')} /></Field>
        <Field label="Days since transplanting"><input {...bind('days')} /></Field>
        <Field label="Typical max °C"><input {...bind('tmax')} /></Field>
        <Field label="Typical min °C"><input {...bind('tmin')} /></Field>
      </div>
      <Result>
        Each day adds <b>{r.perDay} heat units</b> (degrees of daily mean temperature above what the crop needs to grow).{' '}
        {r.days === 0 ? <b>It has had enough heat: check for ripeness now.</b>
          : r.days == null ? 'Too cold for this crop to grow: it is not gaining heat.'
            : <>About <b>{r.days} more days</b> ({r.remaining} heat units left): around <b>{date}</b>. Plan buyers and trucks for that week.</>}
      </Result>
    </>
  )
}

function Shelf() {
  const [f, bind] = useForm({ crop: 'Tomato', temp: 30 })
  const days = shelfLifeDays(f.crop, num(f.temp))
  const rows = [8, 12, 20, 30, 35].map((T) => ({ T, d: shelfLifeDays(f.crop, T) }))
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Crop (ripe)"><CropSelect {...bind('crop', 'text')} /></Field>
        <Field label="Where it is kept (°C)"><input {...bind('temp')} /></Field>
      </div>
      <Result>
        At {num(f.temp)} °C ripe {f.crop.toLowerCase()} keeps about <b>{days >= 2 ? `${days.toFixed(1)} days` : `${Math.round(days * 24)} hours`}</b>.
        It loses about <b>{(100 / days).toFixed(0)}%</b> of its saleable quality each day.
      </Result>
      <table className="mt-3 w-full text-center text-xs">
        <thead><tr className="text-stone-500">{rows.map((r) => <th key={r.T} className="py-1">{r.T} °C</th>)}</tr></thead>
        <tbody><tr className="font-semibold">{rows.map((r) => <td key={r.T} className="rounded bg-stone-50 py-1">{r.d >= 2 ? `${r.d.toFixed(0)} d` : `${Math.round(r.d * 24)} h`}</td>)}</tr></tbody>
      </table>
      <p className="mt-2 text-xs text-stone-500">Shade, a wet gunny cover (evaporative cooling) or a cold room buys you days. Every 10 °C cooler multiplies shelf life by the crop's Q10 (about 2 to 2.5).</p>
    </>
  )
}

function MarketRow({ label, x }) {
  return (
    <tr className="border-t border-leaf-100"><td className="py-1 text-left">{label}</td><td>{x.vehicle}{x.trucks > 1 ? ` × ${x.trucks}` : ''}</td><td>{x.hours} h</td><td>{x.lostPct}%</td><td>{inr(x.transport)}</td><td className="font-bold">{inr(x.net)}</td></tr>
  )
}

function Market() {
  const [f, bind] = useForm({ crop: 'Tomato', kg: 1500, temp: 30, nearPrice: 8, nearKm: 15, farPrice: 12, farKm: 120 })
  const r = useMemo(() => compareMarkets({ kg: num(f.kg), crop: f.crop, tempC: num(f.temp) },
    { pricePerKg: num(f.nearPrice), km: num(f.nearKm) }, { pricePerKg: num(f.farPrice), km: num(f.farKm) }), [f])
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Field label="Crop"><CropSelect {...bind('crop', 'text')} /></Field>
        <Field label="Quantity (kg)"><input {...bind('kg')} /></Field>
        <Field label="Day temperature °C"><input {...bind('temp')} /></Field>
        <Field label="Near mandi ₹/kg"><input {...bind('nearPrice')} /></Field>
        <Field label="Near mandi km"><input {...bind('nearKm')} /></Field>
        <div className="hidden sm:block" />
        <Field label="Far mandi ₹/kg"><input {...bind('farPrice')} /></Field>
        <Field label="Far mandi km"><input {...bind('farKm')} /></Field>
      </div>
      <Result>
        <table className="w-full text-center text-xs">
          <thead><tr className="text-leaf-700"><th className="text-left">Mandi</th><th>Truck</th><th>Road</th><th>Spoils</th><th>Truck ₹</th><th>You get</th></tr></thead>
          <tbody><MarketRow label="Near" x={r.near} /><MarketRow label="Far" x={r.far} /></tbody>
        </table>
        <p className="mt-2 text-sm"><b>{r.better === 'far' ? 'The far mandi' : 'The near mandi'}</b> leaves you <b>{inr(r.gain)} more</b> after the truck (both ways) and what spoils on the road.</p>
      </Result>
    </>
  )
}

function Fertilizer() {
  const d0 = doseForCrop('Tomato')
  const [f, bind, setF] = useForm({ crop: 'Tomato', acres: 1, n: d0.n, p: d0.p, k: d0.k, urea: 266.5, dap: 1350, mop: 1700 })
  const pickCrop = (e) => { const d = doseForCrop(e.target.value); setF((x) => ({ ...x, crop: e.target.value, ...d })) }
  const r = useMemo(() => fertilizerPlan({ n: num(f.n), p: num(f.p), k: num(f.k), acres: num(f.acres, 1),
    prices: { urea: num(f.urea), dap: num(f.dap), mop: num(f.mop) } }), [f])
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Field label="Crop"><CropSelect value={f.crop} onChange={pickCrop} className={field} /></Field>
        <Field label="Acres"><input {...bind('acres')} /></Field>
        <Field label="N kg/acre"><input {...bind('n')} /></Field>
        <Field label="P₂O₅ kg/acre"><input {...bind('p')} /></Field>
        <Field label="K₂O kg/acre"><input {...bind('k')} /></Field>
        <Field label="Urea ₹/45 kg bag"><input {...bind('urea')} /></Field>
        <Field label="DAP ₹/50 kg bag"><input {...bind('dap')} /></Field>
        <Field label="MOP ₹/50 kg bag"><input {...bind('mop')} /></Field>
      </div>
      <Result>
        <ul className="space-y-1">
          <li>DAP: <b>{r.dap.kg} kg</b> → buy <b>{r.dap.buyBags} bag{r.dap.buyBags === 1 ? '' : 's'}</b> ({inr(r.dap.cost)})</li>
          <li>Urea: <b>{r.urea.kg} kg</b> → buy <b>{r.urea.buyBags} bag{r.urea.buyBags === 1 ? '' : 's'}</b> ({inr(r.urea.cost)})</li>
          <li>MOP: <b>{r.mop.kg} kg</b> → buy <b>{r.mop.buyBags} bag{r.mop.buyBags === 1 ? '' : 's'}</b> ({inr(r.mop.cost)})</li>
        </ul>
        <p className="mt-2">Total about <b>{inr(r.total)}</b>. Split urea over 2 to 3 doses; a soil test can cut this bill.</p>
      </Result>
    </>
  )
}

function Money() {
  const [f, bind] = useForm({ cost: 60000, yieldKg: 10000, price: 8 })
  const r = breakEven({ cost: num(f.cost), yieldKg: num(f.yieldKg), pricePerKg: num(f.price) })
  return (
    <>
      <div className="grid grid-cols-3 gap-3">
        <Field label="All costs ₹"><input {...bind('cost')} /></Field>
        <Field label="Expected yield kg"><input {...bind('yieldKg')} /></Field>
        <Field label="Expected price ₹/kg"><input {...bind('price')} /></Field>
      </div>
      <Result>
        You break even at <b>₹{r.bePrice ?? '–'}/kg</b>, or by selling <b>{r.beYield?.toLocaleString('en-IN') ?? '–'} kg</b> at your price.{' '}
        {r.profit >= 0 ? <>Profit at your price: <b>{inr(r.profit)}</b> ({r.safetyPct}% cushion before a loss).</>
          : <>At your price you <b>lose {inr(-r.profit)}</b>: look for a better buyer or cut costs.</>}
      </Result>
    </>
  )
}
