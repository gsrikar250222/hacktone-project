import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Empty, Screen, Txt, s } from '../components/ui'
import { farmQueue, useFarm } from '../lib/farm'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'

/** Offline sync status: what is still on the phone, what the server refused and why, and when we last synced. */
export default function SyncScreen() {
  const { t } = useI18n()
  const { queue, savedAt, fromCache, reload, loading } = useFarm()
  const [busy, setBusy] = useState(false)
  const syncNow = async () => { setBusy(true); await reload(); setBusy(false) }
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      <Txt variant="title">{t.syncStatus}</Txt>
      <Txt variant="small">{fromCache ? `📴 ${t.offlineShort} · ` : ''}{t.lastSynced}: {savedAt ? new Date(savedAt).toLocaleString() : '—'}</Txt>
      <Button title={t.syncNow} busy={busy || loading} onPress={syncNow} />
      {queue.length === 0 ? <Empty text={`✓ ${t.allSynced}`} /> : queue.map((q) => (
        <Card key={q.clientId}>
          <View style={[s.row, { justifyContent: 'space-between' }]}>
            <Txt variant="bold" style={{ flex: 1 }}>{q.label}</Txt>
            <Txt variant="small" style={{ color: q.state === 'failed' ? colors.tomato700 : colors.stone500 }}>{q.state === 'failed' ? t.failedItem : '⏳'}</Txt>
          </View>
          {q.lastError && <Txt variant="small">{q.lastError}</Txt>}
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button variant="ghost" title={t.retryItem} style={{ flex: 1 }} onPress={async () => { await farmQueue.retryNow(q.clientId); await reload() }} />
            <Button variant="ghost" title={t.discard} style={{ flex: 1 }} onPress={async () => { await farmQueue.discard(q.clientId); await reload() }} />
          </View>
        </Card>))}
    </Screen>
  )
}
