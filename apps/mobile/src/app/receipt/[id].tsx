import { router, useLocalSearchParams } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import type { Receipt } from '@harvest/shared'
import { Button, Card, ErrorView, Loading, Screen, Txt, s } from '../../components/ui'
import { api, inr } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { colors } from '../../lib/theme'

/** Digital receipt for a payment the farmer (or FPO) confirmed received. DARE never holds the money. */
export default function ReceiptScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const { t } = useI18n()
  const [r, setR] = useState<Receipt | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    api<Receipt>(`/api/v1/payments/${id}/receipt`).then(setR).catch((e) => setErr(e instanceof Error ? e.message : String(e)))
  }, [id])
  const row = (k: string, v: string) => (
    <View key={k} style={[s.row, { justifyContent: 'space-between', paddingVertical: 4 }]}>
      <Txt variant="small">{k}</Txt><Txt variant="bold" style={{ flexShrink: 1, textAlign: 'right' }}>{v}</Txt>
    </View>
  )
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => (router.canGoBack() ? router.back() : router.replace('/'))} style={{ minHeight: 48 }} />
      <Txt variant="title">🧾 {t.receipt}</Txt>
      {err ? <ErrorView message={err} /> : !r ? <Loading /> : (
        <Card>
          <Txt variant="label">{r.receiptNo}</Txt>
          <Txt variant="h2" style={{ color: colors.leaf700 }}>{inr(r.receivedPaise / 100)}</Txt>
          {row(t.amountReceived, inr(r.receivedPaise / 100))}
          {row('Lot', `${r.caseNo ?? ''} · ${r.crop ?? ''}`)}
          {row('Buyer', r.buyerName ?? '—')}
          {row('Farmer', r.farmerName ?? '—')}
          {r.kg != null && row(t.kg, String(r.kg))}
          {row('UPI / ref', `${r.method?.toUpperCase() ?? '—'} · ${r.reference ?? '—'}`)}
          {r.paidAt && row('✓', new Date(r.paidAt).toLocaleString())}
          <Txt variant="small" style={{ marginTop: 8 }}>{r.note}</Txt>
        </Card>
      )}
    </Screen>
  )
}
