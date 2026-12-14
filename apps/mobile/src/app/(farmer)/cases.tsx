import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import type { RescueCase } from '@harvest/shared'
import { Card, Empty, ErrorView, Loading, Txt, s } from '../../components/ui'
import { inr } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { cachedGet, sosQueue, type QueuedSos } from '../../lib/offline'
import { colors } from '../../lib/theme'

const TONE: Record<string, string> = { rescued: colors.leaf600, in_transit: colors.sky800, accepted: colors.sky800, plan_ready: colors.tomato500, no_feasible_plan: colors.stone500 }

export default function Cases() {
  const { t } = useI18n()
  const [items, setItems] = useState<RescueCase[] | null>(null)
  const [queued, setQueued] = useState<QueuedSos[]>([])
  const [err, setErr] = useState('')
  const [stale, setStale] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const load = useCallback(async () => {
    try { const { data, fromCache } = await cachedGet<RescueCase[]>('/api/v1/cases'); setItems(data); setStale(fromCache); setErr('') }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
    setQueued(await sosQueue.all())
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }} edges={['top']}>
      <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await sosQueue.flush().catch(() => {}); await load(); setRefreshing(false) }} />}>
        <Txt variant="title">{t.myCases}</Txt>
        {stale && <Txt variant="small">{t.offlineShort}</Txt>}
        {queued.map((q) => (
          <Card key={q.localId} style={{ borderStyle: 'dashed' }}>
            <Txt variant="bold">⏳ {String(q.body.crop)} · {String(q.body.qtyKg)} {t.kg}</Txt>
            <Txt variant="small">{t.pendingSync}</Txt>
          </Card>
        ))}
        {err && !items ? <ErrorView message={err} onRetry={load} /> : !items ? <Loading /> : items.length === 0 && queued.length === 0 ? <Empty text={t.noCases} /> : items.map((c, i) => (
          <Pressable key={c.id} accessibilityRole="button" onPress={() => router.push(`/case/${c.id}`)}>
            <Card delay={i * 40}>
              <View style={[s.row, { justifyContent: 'space-between' }]}>
                <Txt variant="label">{c.caseNo}</Txt>
                <Txt variant="small" style={{ color: TONE[c.status] ?? colors.stone500 }}>● {t.status[c.status]}</Txt>
              </View>
              <Txt variant="bold">{c.crop} · {c.qtyKg.toLocaleString('en-IN')} {t.kg}</Txt>
              <Txt variant="small">{new Date(c.createdAt).toLocaleDateString()} · {t.reasons[c.reason]}{c.activePlan?.feasible ? ` · ${inr(c.activePlan.net)}` : ''}</Txt>
            </Card>
          </Pressable>
        ))}
      </ScrollView>
    </SafeAreaView>
  )
}
