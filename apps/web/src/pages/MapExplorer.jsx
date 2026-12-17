import { useEffect, useRef, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { Crosshair, MapPin, Truck } from 'lucide-react'
import { api, apiEnabled, fmtINR } from '../lib/api'
import { useAuth } from '../lib/auth'

// Free vector tiles from OpenFreeMap (OpenStreetMap data): no API key, no account.
const STYLE = 'https://tiles.openfreemap.org/styles/liberty'
const START = { lat: 13.55, lng: 78.5 } // Madanapalle cluster
const COLORS = { lot: '#dc2626', village: '#16a34a', buyer: '#7c3aed', truck: '#d97706', here: '#1c1917' }

function webgl() {
  try { return !!document.createElement('canvas').getContext('webgl2') || !!document.createElement('canvas').getContext('webgl') } catch { return false }
}

function dot(color, size = 14, label = '') {
  const el = document.createElement('div')
  el.style.cssText = `width:${size}px;height:${size}px;border-radius:999px;background:${color};border:2px solid white;box-shadow:0 1px 3px rgba(0,0,0,.4);cursor:pointer`
  if (label) el.setAttribute('aria-label', label)
  return el
}

export default function MapExplorer() {
  const { user, ready } = useAuth()
  if (!apiEnabled) return <Page><p className="text-stone-600">The map needs the Panta Mitra server, and this website is not connected to it.</p></Page>
  if (!ready) return <Page><div className="h-96 animate-pulse rounded-2xl bg-stone-200" /></Page>
  if (!user) return <Navigate to="/login" replace />
  return <Explorer role={user.role} />
}

function Page({ children }) {
  return (
    <section className="mx-auto max-w-7xl px-6 pb-24 pt-28">
      <h1 className="text-3xl font-extrabold text-soil-900">Rescue map</h1>
      <p className="mt-1 text-sm text-stone-600">Tap the map to pick a place. DARE finds stuck lots, farmers, buyers and trucks around it and ranks the best matches.</p>
      <div className="mt-6">{children}</div>
    </section>
  )
}

function Explorer({ role }) {
  const box = useRef(null)
  const map = useRef(null)
  const markers = useRef([])
  const [point, setPoint] = useState(START)
  const [radius, setRadius] = useState(50)
  const [crop, setCrop] = useState('Tomato')
  const [sort, setSort] = useState('net')
  const [show, setShow] = useState({ lot: true, village: true, buyer: true, truck: true })
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const [mapErr, setMapErr] = useState(() => (webgl() ? '' : 'This browser cannot show the map (WebGL is off). The lists below still work.'))

  useEffect(() => {
    if (map.current || !box.current || !webgl()) return
    const m = new maplibregl.Map({ container: box.current, style: STYLE, center: [START.lng, START.lat], zoom: 8 })
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.on('click', (e) => setPoint({ lat: +e.lngLat.lat.toFixed(4), lng: +e.lngLat.lng.toFixed(4) }))
    m.on('error', () => setMapErr('Map tiles could not load. The lists below still work.'))
    map.current = m
    return () => { map.current?.remove(); map.current = null }
  }, [])

  useEffect(() => {
    let off = false
    const q = new URLSearchParams({ lat: point.lat, lng: point.lng, radiusKm: radius, sort, ...(crop ? { crop } : {}) })
    api(`/api/v1/map/nearby?${q}`)
      .then((d) => { if (!off) { setData(d); setErr('') } })
      .catch((e) => { if (!off) setErr(e.message) })
    return () => { off = true }
  }, [point, radius, crop, sort])

  const locate = () => navigator.geolocation?.getCurrentPosition(
    (p) => { const pt = { lat: +p.coords.latitude.toFixed(4), lng: +p.coords.longitude.toFixed(4) }; setPoint(pt); map.current?.flyTo({ center: [pt.lng, pt.lat], zoom: 9 }) },
    () => setErr('Location permission denied. Tap the map instead.'))

  // draw markers
  useEffect(() => {
    const m = map.current
    if (!m) return
    markers.current.forEach((mk) => mk.remove())
    markers.current = []
    const add = (lat, lng, color, size, html, label) => {
      const mk = new maplibregl.Marker({ element: dot(color, size, label) }).setLngLat([lng, lat])
      if (html) mk.setPopup(new maplibregl.Popup({ offset: 12 }).setHTML(html))
      mk.addTo(m)
      markers.current.push(mk)
    }
    add(point.lat, point.lng, COLORS.here, 18, null, 'Selected place')
    if (!data) return
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
    if (show.lot) data.lots.forEach((l) => add(l.lat, l.lng, COLORS.lot, 14, `<b>${esc(l.caseNo)}</b><br>${esc(l.crop)} · ${l.qtyKg} kg<br>${l.hoursLeft ?? '?'} h left · ${esc(l.village)}${l.approximate ? '<br><i>approximate location</i>' : ''}`, `Lot ${l.caseNo}`))
    if (show.village) data.villages.forEach((v) => add(v.lat, v.lng, COLORS.village, 12 + Math.min(v.farmers, 10), `<b>${esc(v.village)}</b><br>${v.farmers} member farmers`, `${v.village} farmers`))
    if (show.buyer) data.buyers.forEach((b) => add(b.lat, b.lng, COLORS.buyer, 14, `<b>${esc(b.businessName)}</b><br>${esc(b.type)} · ${b.remainingKg} kg open<br>${Object.entries(b.pricesPerKg).filter(([, v]) => v != null).map(([g, v]) => `${g} ₹${v}`).join(' · ')}<br>Reliability: ${esc(b.reliability)}`, `Buyer ${b.businessName}`))
    if (show.truck) data.transporters.forEach((t) => add(t.lat, t.lng, COLORS.truck, 13, `<b>${esc(t.name)}</b><br>${esc(t.vehicleType)} · ${t.capacityKg} kg · ₹${t.ratePerKm}/km`, `Truck ${t.name}`))
  }, [data, point, show])

  const fpoSide = ['fpo_admin', 'fpo_staff', 'super_admin'].includes(role)
  return (
    <Page>
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="grid gap-1 font-semibold text-stone-600">Radius
          <select value={radius} onChange={(e) => setRadius(Number(e.target.value))} className="rounded-lg border border-stone-300 px-2 py-1.5">
            {[10, 25, 50, 100, 200, 300].map((r) => <option key={r} value={r}>{r} km</option>)}
          </select>
        </label>
        <label className="grid gap-1 font-semibold text-stone-600">Crop
          <select value={crop} onChange={(e) => setCrop(e.target.value)} className="rounded-lg border border-stone-300 px-2 py-1.5">
            <option value="">All crops</option>{['Tomato', 'Onion', 'Banana', 'Mango', 'Chilli', 'Brinjal'].map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        <label className="grid gap-1 font-semibold text-stone-600">Rank by
          <select value={sort} onChange={(e) => setSort(e.target.value)} className="rounded-lg border border-stone-300 px-2 py-1.5">
            <option value="net">Best farmer earnings</option><option value="urgency">Most urgent</option><option value="distance">Shortest trip</option>
          </select>
        </label>
        <button onClick={locate} className="inline-flex items-center gap-1 rounded-lg bg-white px-3 py-2 font-semibold shadow-sm"><Crosshair size={14} /> Use my location</button>
        <span className="text-stone-500">Selected: {point.lat}, {point.lng}</span>
      </div>
      <div className="mt-3 flex flex-wrap gap-3 text-sm" role="group" aria-label="Map layers">
        {[['lot', 'Stuck lots'], ['village', 'Farmers'], ['buyer', 'Buyers'], ['truck', 'Trucks']].map(([k, label]) => (
          <label key={k} className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={show[k]} onChange={() => setShow({ ...show, [k]: !show[k] })} />
            <span className="inline-block h-3 w-3 rounded-full" style={{ background: COLORS[k] }} />{label}
          </label>))}
      </div>
      <div ref={box} className="mt-3 h-[28rem] w-full overflow-hidden rounded-2xl border border-stone-200 bg-leaf-50" aria-label="Map. Click to choose a place." />
      {mapErr && <p className="mt-2 text-sm text-stone-500">{mapErr}</p>}
      {err && <p role="alert" className="mt-3 text-tomato-700">{err}</p>}
      {data && <>
        <div className="mt-4 grid gap-3 sm:grid-cols-4">
          <Stat n={data.lots.length} label="stuck lots" />
          <Stat n={data.farmerCount} label="farmers registered nearby" />
          <Stat n={data.buyerCount} label="buyers with open capacity" />
          <Stat n={data.transporters.length} label="trucks available" />
        </div>
        <h2 className="mt-8 text-xl font-bold text-soil-900">Best matches</h2>
        <p className="text-xs text-stone-500">{data.note}</p>
        {data.matches.length === 0 ? <p className="mt-3 text-sm text-stone-500">No matches here. Try a bigger radius or another crop.</p> : (
          <ol className="mt-3 grid gap-2">
            {data.matches.map((m) => (
              <li key={`${m.lotId}-${m.offerId}`} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-white p-3 text-sm shadow-sm">
                <div>
                  <div className="font-semibold"><span className="mr-2 rounded-full bg-soil-900 px-2 py-0.5 text-xs text-white">#{m.rank}</span>
                    {fpoSide ? <Link className="underline" to={`/fpo/cases/${m.lotId}`}>{m.caseNo}</Link> : m.caseNo} → {m.buyerName}</div>
                  <div className="mt-1 text-stone-600">{m.why}</div>
                  {m.truck && <div className="mt-1 inline-flex items-center gap-1 text-stone-600"><Truck size={13} /> {m.truck.name}, {m.truck.vehicleType} ({m.truck.capacityKg} kg)</div>}
                </div>
                {m.estNet != null && <div className="text-right"><div className="text-lg font-bold text-leaf-700">{fmtINR(m.estNet)}</div><div className="text-xs text-stone-500">estimated to farmer</div></div>}
              </li>))}
          </ol>)}
        {fpoSide && data.villages.length > 0 && <>
          <h2 className="mt-8 text-xl font-bold text-soil-900">Member farmers by village</h2>
          <ul className="mt-2 flex flex-wrap gap-2 text-sm">{data.villages.map((v) => <li key={v.village} className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 shadow-sm"><MapPin size={13} /> {v.village}: {v.farmers}</li>)}</ul>
        </>}
      </>}
      <p className="mt-6 text-xs text-stone-500">Map tiles: OpenFreeMap, data © OpenStreetMap contributors.</p>
    </Page>
  )
}

const Stat = ({ n, label }) => <div className="rounded-2xl bg-white p-4 shadow-sm"><div className="text-2xl font-extrabold text-soil-900">{n}</div><div className="text-xs text-stone-500">{label}</div></div>
