import { useCallback, useState } from 'react'
import { View } from 'react-native'
import { useFocusEffect } from 'expo-router'
import { Card, Chip, Empty, ErrorView, Loading, Screen, Txt, s } from '../../components/ui'
import { inr } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { cachedGet } from '../../lib/offline'
import { CROPS } from '../../lib/sos'
import { colors } from '../../lib/theme'

type Row = { date: string; market: string; district: string; modalPrice: number; source: string }
type Prices = { items: Row[]; lastUpdated: string | null }

/** 7-day mandi price trends per market (cached for offline use). */
export default function PricesScreen() {
  const { t, lang } = useI18n()
  const [crop, setCrop] = useState('Tomato')
  const [data, setData] = useState<Prices | null>(null)
  const [stale, setStale] = useState(false)
  const [err, setErr] = useState('')
  const load = useCallback(async () => {
    setData(null)
    try { const r = await cachedGet<Prices>(`/api/v1/prices?commodity=${crop}&days=7`); setData(r.data); setStale(r.fromCache); setErr('') }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [crop])
  useFocusEffect(useCallback(() => { load() }, [load]))

  const markets = data ? Object.entries(data.items.reduce<Record<string, Row[]>>((m, r) => ((m[r.market] ??= []).push(r), m), {})) : []
  return (
    <Screen>
      <Txt variant="title">{t.prices}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={crop === c.id} onPress={() => setCrop(c.id)} />)}
      </View>
      {err && !data ? <ErrorView message={err} onRetry={load} /> : !data ? <Loading /> : markets.length === 0 ? <Empty text={t.noPrices} /> : markets.map(([market, rows]) => {
        const max = Math.max(...rows.map((r) => r.modalPrice))
        const last = rows[rows.length - 1], first = rows[0]
        const down = last.modalPrice < first.modalPrice
        return (
          <Card key={market}>
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="bold">{market}</Txt>
              <Txt variant="h2" style={{ color: down ? colors.tomato600 : colors.leaf700 }}>{inr(last.modalPrice / 100)}{t.perKg} {down ? '↓' : '↑'}</Txt>
            </View>
            <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 6, height: 64 }} accessibilityLabel={`${market} 7 day trend`}>
              {rows.map((r) => <View key={r.date} style={{ flex: 1, height: `${(r.modalPrice / max) * 100}%`, borderRadius: 4, backgroundColor: down ? colors.tomato100 : colors.leaf100 }} />)}
            </View>
            <Txt variant="small">{last.district} · {last.source}</Txt>
          </Card>
        )
      })}
      {data?.lastUpdated && <Txt variant="small">{t.pricesUpdated}: {new Date(data.lastUpdated).toLocaleString()}{stale ? ` · ${t.offlineShort}` : ''}</Txt>}
    </Screen>
  )
}
