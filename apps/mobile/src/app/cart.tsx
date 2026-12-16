import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Empty, ErrorView, Field, Loading, Screen, Txt, s } from '../components/ui'
import { api } from '../lib/api'
import { rupees } from '../lib/farm'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'

type Item = { caseId: string; caseNo: string | null; crop: string | null; lotKg: number; maxKg: number; allocatedKg: number; rank: number | null
  allocationNote: string | null; available: boolean; hoursLeft: number | null; distanceKm: number; maxSpendPaise: number
  pricesPerKg: { A: number | null; B: number | null; C: number | null } }
type Cart = { status: string; totalCapacityKg: number | null; items: Item[]; totals: { allocatedKg: number; maxSpendPaise: number; lots: number }
  method: string; note: string }

/** Multi-lot buyer cart: one capacity across several lots, split rescue-first; checkout sends one offer per lot. */
export default function CartScreen() {
  const { t } = useI18n()
  const [cart, setCart] = useState<Cart | null>(null)
  const [cap, setCap] = useState('')
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    try { const c = await api<Cart>('/api/v1/buyer/cart'); setCart(c); setCap(c.totalCapacityKg ? String(c.totalCapacityKg) : ''); setErr('') }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))
  const call = async (fn: () => Promise<Cart>, done?: string) => {
    setBusy(true); setMsg('')
    try { setCart(await fn()); if (done) setMsg(done) } catch (e) { setMsg(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const saveCap = () => call(() => api<Cart>('/api/v1/buyer/cart/capacity', { method: 'PUT', body: { totalCapacityKg: cap ? Number(cap) : null } }))
  const remove = (id: string) => call(() => api<Cart>(`/api/v1/buyer/cart/items/${id}`, { method: 'DELETE' }))
  const checkout = () => call(() => api<Cart>('/api/v1/buyer/cart/checkout', { method: 'POST', body: { validHours: 12 } }), t.cartSent)

  if (err && !cart) return <Screen><ErrorView message={err} onRetry={load} /></Screen>
  if (!cart) return <Loading />
  const sent = cart.status === 'checked_out'
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      <Txt variant="title">🛒 {t.cart}</Txt>
      {!!msg && <View accessibilityLiveRegion="polite"><Txt style={{ color: msg === t.cartSent ? colors.leaf700 : colors.tomato700 }}>{msg}</Txt></View>}
      {cart.items.length === 0 ? <Empty text={t.cartEmpty} /> : <>
        {!sent && <Card>
          <Field label={t.totalCapacity} keyboardType="number-pad" value={cap} onChangeText={(v) => setCap(v.replace(/\D/g, ''))} />
          <Button variant="ghost" title={t.save} busy={busy} onPress={saveCap} />
          <Txt variant="small">{cart.method}</Txt>
        </Card>}
        {cart.items.map((it) => (
          <Card key={it.caseId} style={!it.available ? { opacity: 0.6 } : undefined}>
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="bold" style={{ flex: 1 }}>{it.rank ? `#${it.rank} · ` : ''}{it.caseNo} · {it.crop}</Txt>
              {!sent && <Button variant="ghost" title="✕" style={{ minHeight: 44, paddingHorizontal: 12 }} onPress={() => remove(it.caseId)} />}
            </View>
            <Txt variant="small">{it.lotKg.toLocaleString('en-IN')} {t.kg} · {it.distanceKm} {t.km}{it.hoursLeft != null ? ` · ⏱ ${Math.round(it.hoursLeft)} ${t.hoursLeft}` : ''}</Txt>
            <Txt>{t.allocated}: <Txt variant="bold">{it.allocatedKg.toLocaleString('en-IN')} / {it.maxKg.toLocaleString('en-IN')} {t.kg}</Txt></Txt>
            {!!it.allocationNote && <Txt variant="small">{it.allocationNote}</Txt>}
          </Card>))}
        <Card>
          <View style={[s.row, { justifyContent: 'space-between' }]}><Txt>{t.allocated}</Txt><Txt variant="bold">{cart.totals.allocatedKg.toLocaleString('en-IN')} {t.kg}</Txt></View>
          <View style={[s.row, { justifyContent: 'space-between' }]}><Txt>{t.maxSpend}</Txt><Txt variant="bold">{rupees(cart.totals.maxSpendPaise)}</Txt></View>
          <Txt variant="small">{cart.note}</Txt>
        </Card>
        {!sent && <Button title={t.sendOffers} busy={busy} disabled={!cart.totals.allocatedKg} onPress={checkout} />}
      </>}
    </Screen>
  )
}
