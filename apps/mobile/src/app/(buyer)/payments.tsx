import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Empty, ErrorView, Field, Loading, Screen, Txt, s } from '../../components/ui'
import { api, inr } from '../../lib/api'
import type { PaymentRow } from '../../lib/buyer'
import { useI18n } from '../../lib/i18n'
import { cachedGet } from '../../lib/offline'
import { colors } from '../../lib/theme'

/** Screen 43: payments due to farmers and invoices. */
export default function Payments() {
  const { t } = useI18n()
  const [items, setItems] = useState<PaymentRow[] | null>(null)
  const [err, setErr] = useState('')
  const [ref, setRef] = useState<Record<string, string>>({})
  const load = useCallback(async () => {
    try { setItems((await cachedGet<PaymentRow[]>('/api/v1/payments')).data); setErr('') } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))
  const pay = async (p: PaymentRow) => {
    try { await api(`/api/v1/payments/${p.id}/paid`, { method: 'POST', body: { method: 'upi', reference: ref[p.id] } }); await load() }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  return (
    <Screen>
      <Txt variant="title">{t.payments}</Txt>
      {err && !items ? <ErrorView message={err} onRetry={load} /> : !items ? <Loading /> : items.length === 0 ? <Empty text={t.empty} /> : items.map((p) => (
        <Card key={p.id}>
          <View style={[s.row, { justifyContent: 'space-between' }]}>
            <Txt variant="label">{p.caseNo}</Txt>
            <Txt variant="small" style={{ color: p.status === 'paid' ? colors.leaf700 : colors.sun500 }}>● {p.status === 'paid' ? t.paid : t.pending}</Txt>
          </View>
          <Txt variant="h2">{inr(p.amount)}</Txt>
          {p.status === 'paid' ? <>
            <Txt variant="small">{p.method?.toUpperCase()} · {p.reference} · {p.paidAt && new Date(p.paidAt).toLocaleString()}</Txt>
            <Button variant="ghost" title={`🧾 ${t.receipt}`} onPress={() => router.push(`/receipt/${p.id}`)} />
          </> : (
            <>
              <Field label={t.reference} value={ref[p.id] ?? ''} onChangeText={(v) => setRef({ ...ref, [p.id]: v })} autoCapitalize="characters" />
              <Button variant="secondary" title={t.markPaid} disabled={(ref[p.id] ?? '').length < 3} onPress={() => pay(p)} />
            </>
          )}
        </Card>
      ))}
      {!!err && items && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
    </Screen>
  )
}
