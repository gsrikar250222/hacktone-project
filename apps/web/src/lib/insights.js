/* Pure helpers behind the farmer dashboard's weather advice, best-price hint and WhatsApp share text. */

/** Pure: turn an Open-Meteo daily forecast into days + one piece of advice.  */
export function weatherAdvice(daily) {
  const days = (daily?.time || []).map((d, i) => ({
    date: d, tmax: daily.temperature_2m_max?.[i], tmin: daily.temperature_2m_min?.[i],
    rainProb: daily.precipitation_probability_max?.[i] ?? 0, rainMm: daily.precipitation_sum?.[i] ?? 0,
  }))
  const soon = days.slice(0, 2)
  if (soon.some((d) => d.rainProb >= 60 || d.rainMm >= 5)) return { days, kind: 'rain' }
  if (soon.some((d) => (d.tmax ?? 0) >= 36)) return { days, kind: 'hot' }
  return { days, kind: 'good' }
}

/** Pure: best market today and how prices moved this week.  */
export function bestMarket(items) {
  if (!items?.length) return null
  const byMarket = new Map()
  for (const r of items) {
    const m = byMarket.get(r.market) || []
    m.push(r)
    byMarket.set(r.market, m)
  }
  let best = null
  for (const [market, rows] of byMarket) {
    rows.sort((a, b) => (a.date < b.date ? -1 : 1))
    const first = rows[0], last = rows[rows.length - 1]
    const change = rows.length > 1 && first.modalPrice ? Math.round(((last.modalPrice - first.modalPrice) / first.modalPrice) * 100) : null
    if (!best || last.modalPrice > best.last.modalPrice) best = { market, district: last.district, last, change }
  }
  return { market: best.market, district: best.district, perKg: best.last.modalPrice / 100, date: best.last.date, change: best.change }
}

/** The message a farmer shares on WhatsApp: crop, quantity, place, urgency and the lot's public page link. */
export function lotShareText({ crop, qtyKg, place, spoilageDeadline, url }, now = Date.now()) {
  const hours = spoilageDeadline ? Math.round((new Date(spoilageDeadline).getTime() - now) / 3600000) : null
  const left = hours && hours > 0 ? ` Must move within ${hours} hours.` : ''
  return `${crop} ${Number(qtyKg).toLocaleString('en-IN')} kg ready${place ? ` near ${place}` : ''}.${left} Buyers: contact our FPO on Panta Mitra.${url ? ` ${url}` : ''}`
}
