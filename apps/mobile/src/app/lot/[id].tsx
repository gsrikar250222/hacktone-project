import { router, useLocalSearchParams } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Field, GradeBar, Screen, Txt } from '../../components/ui'
import { api } from '../../lib/api'
import type { Lot } from '../../lib/buyer'
import { useI18n } from '../../lib/i18n'
import { colors } from '../../lib/theme'

/** Screen 39: lot detail + make an offer (prices per grade, capacity, validity). */
export default function LotDetail() {
  const { id, lot } = useLocalSearchParams<{ id: string; lot?: string }>()
  const l: Lot | null = lot ? JSON.parse(lot) : null
  const { t } = useI18n()
  const [p, setP] = useState({ A: '', B: '', C: '', cap: String(l?.qtyKg ?? ''), hours: '12' })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const send = async () => {
    setBusy(true); setMsg('')
    const num = (v: string) => (v ? Number(v) : null)
    try {
      await api(`/api/v1/surplus/${id}/offer`, { method: 'POST', body: { pricesPerKg: { A: num(p.A), B: num(p.B), C: num(p.C) }, capacityKg: Number(p.cap), validHours: Number(p.hours) } })
      setMsg(t.offerSent)
    } catch (e) { setMsg(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  // Cart: same prices, but capacity is shared across several lots and split rescue-first at checkout.
  const addToCart = async () => {
    setBusy(true); setMsg('')
    const num = (v: string) => (v ? Number(v) : null)
    try {
      await api(`/api/v1/buyer/cart/items/${id}`, { method: 'PUT', body: { pricesPerKg: { A: num(p.A), B: num(p.B), C: num(p.C) }, maxKg: Number(p.cap) } })
      setMsg(t.inCart)
    } catch (e) { setMsg(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      {l && (
        <Card>
          <Txt variant="label">{l.caseNo} · {l.village}, {l.district}</Txt>
          <Txt variant="h2">{l.crop} · {l.qtyKg.toLocaleString('en-IN')} {t.kg}</Txt>
          {l.grade && <><GradeBar A={Number(l.grade.A)} B={Number(l.grade.B)} C={Number(l.grade.C)} /><Txt variant="small">A {String(l.grade.A)}% · B {String(l.grade.B)}% · C {String(l.grade.C)}%{l.gradeModel ? ` · ${l.gradeModel}` : ''}</Txt></>}
          <Txt variant="small">{l.distanceKm} {t.km} · ⏱ {Math.round(l.hoursLeft ?? 0)} {t.hoursLeft}</Txt>
        </Card>
      )}
      <Txt variant="h2">{t.makeOffer}</Txt>
      <View style={{ flexDirection: 'row', gap: 8 }}>
        {(['A', 'B', 'C'] as const).map((g) => <View key={g} style={{ flex: 1 }}><Field label={`${g} ${t.pricePerKg}`} keyboardType="decimal-pad" value={p[g]} onChangeText={(v) => setP({ ...p, [g]: v.replace(/[^\d.]/g, '') })} /></View>)}
      </View>
      <Field label={t.capacity} keyboardType="number-pad" value={p.cap} onChangeText={(v) => setP({ ...p, cap: v.replace(/\D/g, '') })} />
      <Field label={t.validFor} keyboardType="number-pad" value={p.hours} onChangeText={(v) => setP({ ...p, hours: v.replace(/\D/g, '') })} />
      <Button title={t.makeOffer} busy={busy} onPress={send} disabled={!(p.A || p.B || p.C) || !(Number(p.cap) > 0)} />
      <Button title={`🛒 ${t.addToCart}`} variant="ghost" busy={busy} onPress={addToCart} disabled={!(p.A || p.B || p.C) || !(Number(p.cap) > 0)} />
      <Button title={t.viewCart} variant="ghost" onPress={() => router.push('/cart')} />
      {!!msg && <View accessibilityLiveRegion="polite"><Txt style={{ color: msg === t.offerSent || msg === t.inCart ? colors.leaf700 : colors.tomato700 }}>{msg}</Txt></View>}
    </Screen>
  )
}
