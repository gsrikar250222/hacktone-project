import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { Pressable, View } from 'react-native'
import { Card, Chip, Empty, ErrorView, GradeBar, Loading, Screen, Txt, s } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import type { Lot } from '../../lib/buyer'
import { useI18n } from '../../lib/i18n'
import { cachedGet } from '../../lib/offline'
import { useRealtime } from '../../lib/realtime'
import { colors } from '../../lib/theme'

/** Screen 38: stuck lots near the buyer, as a list and a schematic map (no map API key needed). */
export default function Surplus() {
  const { t } = useI18n()
  const { me } = useAuth()
  const [radius, setRadius] = useState(150)
  const [filter, setFilter] = useState<'all' | 'urgent' | 'big' | 'gradeA'>('all')
  const query = { all: '', urgent: '&sort=urgency', big: '&minKg=1000&sort=qty', gradeA: '&grade=A&minGradePct=50' }[filter]
  const [lots, setLots] = useState<Lot[] | null>(null)
  const [err, setErr] = useState('')
  const load = useCallback(async () => {
    try { setLots((await cachedGet<Lot[]>(`/api/v1/surplus?radiusKm=${radius}${query}`)).data); setErr('') } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [radius, query])
  useFocusEffect(useCallback(() => { load() }, [load]))
  useRealtime((e) => { if (e.event === 'plan.updated') load() })
  const home = me?.buyer?.location.coordinates
  return (
    <Screen>
      <View style={[s.row, { justifyContent: 'space-between' }]}>
        <Txt variant="title" style={{ flex: 1 }}>{t.surplusNear}</Txt>
        <Chip label={`🛒 ${t.cart}`} role="button" onPress={() => router.push('/cart')} />
      </View>
      <View style={{ flexDirection: 'row', gap: 8 }}>{[50, 150, 300].map((r) => <Chip key={r} label={`${r} ${t.km}`} selected={radius === r} onPress={() => setRadius(r)} />)}</View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {([['all', t.allLots], ['urgent', t.urgentFirst], ['big', t.bigLots], ['gradeA', t.gradeAOnly]] as const).map(([k, label]) => (
          <Chip key={k} label={label} selected={filter === k} onPress={() => setFilter(k)} />))}
      </View>
      {home && lots && lots.length > 0 && <MiniMap home={{ lng: home[0], lat: home[1] }} lots={lots} radius={radius} />}
      {err && !lots ? <ErrorView message={err} onRetry={load} /> : !lots ? <Loading /> : lots.length === 0 ? <Empty text={t.noSurplus} /> : lots.map((l, i) => (
        <Pressable key={l.caseId} accessibilityRole="button" onPress={() => router.push({ pathname: '/lot/[id]', params: { id: l.caseId, lot: JSON.stringify(l) } })}>
          <Card delay={i * 40}>
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="label">{l.caseNo} · {l.village}</Txt><Txt variant="small">{l.distanceKm} {t.km} {t.away}</Txt>
            </View>
            <Txt variant="h2">{l.crop} · {l.qtyKg.toLocaleString('en-IN')} {t.kg}</Txt>
            {l.grade && <GradeBar A={Number(l.grade.A)} B={Number(l.grade.B)} C={Number(l.grade.C)} />}
            {l.hoursLeft != null && <Txt variant="small" style={{ color: l.hoursLeft < 24 ? colors.tomato600 : colors.stone500 }}>⏱ {Math.round(l.hoursLeft)} {t.hoursLeft}</Txt>}
          </Card>
        </Pressable>
      ))}
    </Screen>
  )
}

function MiniMap({ home, lots, radius }: { home: { lat: number; lng: number }; lots: Lot[]; radius: number }) {
  const span = radius / 111 // degrees
  const pos = (lat: number, lng: number) => ({ left: `${50 + ((lng - home.lng) / span) * 45}%` as const, top: `${50 - ((lat - home.lat) / span) * 45}%` as const })
  return (
    <View accessibilityLabel="map of nearby lots" style={{ height: 220, borderRadius: 24, backgroundColor: colors.leaf50, borderWidth: 1, borderColor: colors.stone200, overflow: 'hidden' }}>
      <View style={{ position: 'absolute', left: '5%', top: '5%', width: '90%', height: '90%', borderRadius: 999, borderWidth: 1, borderColor: colors.leaf100 }} />
      <View style={{ position: 'absolute', ...pos(home.lat, home.lng), width: 16, height: 16, marginLeft: -8, marginTop: -8, borderRadius: 8, backgroundColor: colors.violet600 }} />
      {lots.map((l) => (
        <View key={l.caseId} style={{ position: 'absolute', ...pos(l.lat, l.lng), width: 14, height: 14, marginLeft: -7, marginTop: -7, borderRadius: 7, backgroundColor: colors.tomato500, borderWidth: 2, borderColor: colors.white }} />
      ))}
    </View>
  )
}
