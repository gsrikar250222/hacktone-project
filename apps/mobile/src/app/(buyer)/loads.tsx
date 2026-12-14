import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import { Card, Empty, ErrorView, Loading, Screen, Txt, s } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import type { Load } from '../../lib/buyer'
import { useI18n } from '../../lib/i18n'
import { cachedGet } from '../../lib/offline'
import { useRealtime } from '../../lib/realtime'
import { colors } from '../../lib/theme'

/** Screen 36: incoming loads, live. */
export default function Loads() {
  const { t } = useI18n()
  const { me } = useAuth()
  const [items, setItems] = useState<Load[] | null>(null)
  const [err, setErr] = useState('')
  const load = useCallback(async () => {
    try { setItems((await cachedGet<Load[]>('/api/v1/loads')).data); setErr('') } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))
  useRealtime((e) => { if (e.event === 'shipment.updated' || e.event === 'notification') load() })
  const active = items?.filter((x) => ['assigned', 'picked_up'].includes(x.status)) ?? []
  const done = items?.filter((x) => !['assigned', 'picked_up'].includes(x.status)) ?? []
  return (
    <Screen>
      <View style={[s.row, { justifyContent: 'space-between' }]}>
        <View style={{ flex: 1 }}><Txt variant="small">{me?.buyer?.businessName}</Txt><Txt variant="title">{t.incoming}</Txt></View>
        <Pressable accessibilityRole="button" accessibilityLabel={t.notifications} onPress={() => router.push('/notifications')}
          style={{ width: 52, height: 52, borderRadius: 26, backgroundColor: colors.white, alignItems: 'center', justifyContent: 'center' }}><Text style={{ fontSize: 24 }}>🔔</Text></Pressable>
      </View>
      {err && !items ? <ErrorView message={err} onRetry={load} /> : !items ? <Loading /> : items.length === 0 ? <Empty text={t.noLoads} /> : (
        [...active, ...done].map((l, i) => (
          <Pressable key={l.id} accessibilityRole="button" onPress={() => router.push(`/load/${l.id}`)}>
            <Card delay={i * 40} style={active.includes(l) ? { borderColor: colors.violet600, borderWidth: 2 } : { opacity: 0.7 }}>
              <View style={[s.row, { justifyContent: 'space-between' }]}>
                <Txt variant="label">{l.caseNo} · {l.village}</Txt><Txt variant="small">{l.status.replace(/_/g, ' ')}{l.buyerConfirmed ? ' ✓' : ''}</Txt>
              </View>
              <Txt variant="h2">{l.crop} · {l.kg.toLocaleString('en-IN')} {t.kg}</Txt>
              <Txt variant="small">{l.items.map((x) => `${x.grade} ${x.kg}kg @ ₹${x.price}`).join(' · ')}</Txt>
              {l.eta && <Txt variant="small">{t.eta} {new Date(l.eta).toLocaleString()}</Txt>}
            </Card>
          </Pressable>
        ))
      )}
    </Screen>
  )
}
