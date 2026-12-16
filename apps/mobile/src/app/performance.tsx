import { router } from 'expo-router'
import { View } from 'react-native'
import { Button, Card, ErrorView, Loading, Screen, Txt, s } from '../components/ui'
import { rupees, useFarm } from '../lib/farm'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'

/** Farmer performance: a transparent guidance score with every part shown. It never changes prices or buyers. */
export default function PerformanceScreen() {
  const { t } = useI18n()
  const { data, error, loading, reload } = useFarm()
  const p = data?.performance
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      <Txt variant="title">{t.myPerformance}</Txt>
      {loading && !p ? <Loading /> : error && !p ? <ErrorView message={error} onRetry={reload} /> : p && <>
        <Card>
          <Txt variant="label">{t.score}</Txt>
          <Txt variant="title" style={{ color: colors.leaf700 }}>{p.score.score == null ? t.noScore : `${p.score.score} / 100`}</Txt>
          {p.score.parts.map((x) => (
            <View key={x.component} style={{ gap: 4 }}>
              <View style={[s.row, { justifyContent: 'space-between' }]}>
                <Txt variant="small">{t.components[x.component] ?? x.component} ({x.weight}%)</Txt><Txt variant="bold">{Math.round(x.points)}</Txt>
              </View>
              <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.stone100, overflow: 'hidden' }} accessibilityLabel={`${x.component} ${Math.round(x.points)} of 100`}>
                <View style={{ width: `${Math.max(0, Math.min(100, x.points))}%`, height: 8, backgroundColor: colors.leaf500 }} />
              </View>
            </View>))}
        </Card>
        <Card>
          <Row k={t.lotsReported} v={String(p.lots.reported)} />
          <Row k={t.lotsRescued} v={String(p.lots.rescued)} />
          <Row k={t.earned} v={rupees(p.earnings.settledNetPaise)} />
          <Row k={t.received} v={rupees(p.earnings.receivedPaise)} />
          <Row k={t.avgGap} v={p.listing.avgGapPct == null ? '—' : `${p.listing.avgGapPct}%`} />
          <Row k={t.hoursToAccept} v={p.responsiveness.avgHoursToAccept == null ? '—' : String(p.responsiveness.avgHoursToAccept)} />
        </Card>
        <Txt variant="small">{p.disclaimer}</Txt>
      </>}
    </Screen>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  return <View style={[s.row, { justifyContent: 'space-between' }]}><Txt>{k}</Txt><Txt variant="bold">{v}</Txt></View>
}
