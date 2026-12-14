import { router, useFocusEffect } from 'expo-router'
import { useCallback, useEffect, useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import Animated, { useAnimatedStyle, useSharedValue, withRepeat, withTiming, useReducedMotion } from 'react-native-reanimated'
import type { RescueCase } from '@harvest/shared'
import { Card, Screen, Txt, s } from '../../components/ui'
import { inr } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { cachedGet, sosQueue } from '../../lib/offline'
import { colors } from '../../lib/theme'

type Prices = { items: { market: string; modalPrice: number; date: string }[]; lastUpdated: string | null }

export default function Home() {
  const { t } = useI18n()
  const { me } = useAuth()
  const [active, setActive] = useState<RescueCase | null>(null)
  const [prices, setPrices] = useState<Prices | null>(null)
  const [queued, setQueued] = useState(0)

  useFocusEffect(useCallback(() => {
    cachedGet<RescueCase[]>('/api/v1/cases?limit=5').then(({ data }) =>
      setActive(data.find((c) => !['rescued', 'cancelled', 'no_feasible_plan'].includes(c.status)) ?? null)).catch(() => {})
    cachedGet<Prices>('/api/v1/prices?commodity=Tomato&days=1').then(({ data }) => setPrices(data)).catch(() => {})
    sosQueue.all().then((q) => setQueued(q.length))
  }, []))

  const reduce = useReducedMotion()
  const pulse = useSharedValue(0)
  useEffect(() => { if (!reduce) pulse.value = withRepeat(withTiming(1, { duration: 1800 }), -1) }, [reduce, pulse])
  const ring = useAnimatedStyle(() => ({ transform: [{ scale: 1 + pulse.value * 0.25 }], opacity: 0.5 - pulse.value * 0.5 }))
  const latest = prices ? Object.values(Object.fromEntries(prices.items.map((p) => [p.market, p]))) : []

  return (
    <Screen>
      <View style={[s.row, { justifyContent: 'space-between' }]}>
        <View style={{ flex: 1 }}>
          <Txt variant="small">{t.hello} 🙏</Txt>
          <Txt variant="title">{me?.user.name ?? t.appName}</Txt>
        </View>
        <Pressable accessibilityRole="button" accessibilityLabel={t.notifications} onPress={() => router.push('/notifications')}
          style={{ width: 52, height: 52, borderRadius: 26, backgroundColor: colors.white, alignItems: 'center', justifyContent: 'center' }}>
          <Text style={{ fontSize: 24 }}>🔔</Text>
        </Pressable>
      </View>

      <View style={{ alignItems: 'center', paddingVertical: 16 }}>
        <Animated.View style={[{ position: 'absolute', top: 16, width: 220, height: 220, borderRadius: 110, backgroundColor: colors.tomato500 }, ring]} />
        <Pressable accessibilityRole="button" accessibilityLabel={`${t.sos}. ${t.sosSub}`} onPress={() => router.push('/sos/voice')}
          style={({ pressed }) => ({ width: 220, height: 220, borderRadius: 110, backgroundColor: pressed ? colors.tomato600 : colors.tomato500,
            alignItems: 'center', justifyContent: 'center', padding: 24, shadowColor: colors.tomato500, shadowOpacity: 0.4, shadowRadius: 20, elevation: 8 })}>
          <Text style={{ fontSize: 44 }}>🆘</Text>
          <Txt variant="h2" style={{ color: colors.white, textAlign: 'center' }}>{t.sos}</Txt>
        </Pressable>
        <Txt variant="small" style={{ textAlign: 'center', marginTop: 12 }}>{t.sosSub}</Txt>
      </View>

      {queued > 0 && <Card><Txt variant="bold">⏳ {t.pendingSync}: {queued}</Txt><Txt variant="small">{t.queued}</Txt></Card>}

      {active && (
        <Pressable accessibilityRole="button" onPress={() => router.push(`/case/${active.id}`)}>
          <Card style={{ borderColor: colors.leaf500, borderWidth: 2 }}>
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="label">{t.activeCase} · {active.caseNo}</Txt>
              <Txt variant="small">{t.status[active.status as keyof typeof t.status]}</Txt>
            </View>
            <Txt variant="h2">{active.crop} · {active.qtyKg.toLocaleString('en-IN')} {t.kg}</Txt>
            {active.activePlan?.feasible && <Txt variant="bold" style={{ color: colors.leaf700 }}>{t.youEarn}: {inr(active.activePlan.net)}</Txt>}
          </Card>
        </Pressable>
      )}

      <Card>
        <Txt variant="h2">{t.todayPrices}</Txt>
        {latest.length === 0 ? <Txt variant="small">{t.noPrices}</Txt> : latest.map((p) => (
          <View key={p.market} style={[s.row, { justifyContent: 'space-between' }]}>
            <Txt>{p.market}</Txt><Txt variant="bold">{inr(p.modalPrice / 100)}{t.perKg}</Txt>
          </View>
        ))}
        {prices?.lastUpdated && <Txt variant="small">{t.pricesUpdated}: {new Date(prices.lastUpdated).toLocaleString()}</Txt>}
      </Card>

      <Card>
        <Txt variant="h2">💡 {t.tips}</Txt>
        <Txt>{t.tip1}</Txt>
        <Txt>{t.tip2}</Txt>
      </Card>
    </Screen>
  )
}
