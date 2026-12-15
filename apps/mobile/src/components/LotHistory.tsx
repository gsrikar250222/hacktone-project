import { useEffect, useState } from 'react'
import { View } from 'react-native'
import type { LotHistory as LH } from '@harvest/shared'
import { api } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'
import { Card, Txt } from './ui'

/** Dated history of one lot (what the lot's QR code shows, plus the parties' own events). */
export function LotHistory({ caseId, refreshKey }: { caseId: string; refreshKey?: unknown }) {
  const { t } = useI18n()
  const [h, setH] = useState<LH | null>(null)
  useEffect(() => { api<LH>(`/api/v1/lots/${caseId}/history`).then(setH).catch(() => setH(null)) }, [caseId, refreshKey])
  if (!h || h.timeline.length === 0) return null
  return (
    <Card>
      <Txt variant="h2">📜 {t.lotHistory} · {h.caseNo}</Txt>
      {h.timeline.map((e, i) => (
        <View key={i} style={{ flexDirection: 'row', gap: 8, paddingVertical: 4, borderTopWidth: i ? 1 : 0, borderColor: colors.stone100 }}>
          <Txt variant="small" style={{ width: 92 }}>{new Date(e.at).toLocaleString([], { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}</Txt>
          <Txt variant="small" style={{ flex: 1 }}>{e.label}</Txt>
        </View>
      ))}
    </Card>
  )
}
