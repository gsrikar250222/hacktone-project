import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { Pressable } from 'react-native'
import { Button, Card, Empty, ErrorView, Loading, Screen, Txt } from '../components/ui'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { cachedGet } from '../lib/offline'
import { useRealtime } from '../lib/realtime'
import { colors } from '../lib/theme'

type N = { id: string; type: string; title: string; body: string; data: Record<string, string>; readAt: string | null; createdAt: string }

export default function Notifications() {
  const { t } = useI18n()
  const [items, setItems] = useState<N[] | null>(null)
  const [err, setErr] = useState('')
  const load = useCallback(async () => {
    try { setItems((await cachedGet<N[]>('/api/v1/notifications')).data); setErr('') } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))
  useRealtime((e) => { if (e.event === 'notification') load() })
  const open = async (n: N) => {
    api(`/api/v1/notifications/${n.id}/read`, { method: 'POST' }).catch(() => {})
    if (n.data.caseId) router.push(`/case/${n.data.caseId}`)
    else if (n.data.shipmentId) router.push(`/load/${n.data.shipmentId}`)
  }
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      <Txt variant="title">{t.notifications}</Txt>
      {err && !items ? <ErrorView message={err} onRetry={load} /> : !items ? <Loading /> : items.length === 0 ? <Empty text={t.noNotifications} /> : (
        <>
          <Button variant="ghost" title={t.markAllRead} onPress={async () => { await api('/api/v1/notifications/read-all', { method: 'POST' }).catch(() => {}); load() }} />
          {items.map((n) => (
            <Pressable key={n.id} accessibilityRole="button" onPress={() => open(n)}>
              <Card style={!n.readAt ? { borderColor: colors.tomato500 } : undefined}>
                <Txt variant="bold">{n.readAt ? '' : '● '}{n.title}</Txt>
                <Txt>{n.body}</Txt>
                <Txt variant="small">{new Date(n.createdAt).toLocaleString()}</Txt>
              </Card>
            </Pressable>
          ))}
        </>
      )}
    </Screen>
  )
}
