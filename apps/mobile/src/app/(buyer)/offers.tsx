import { useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Chip, Empty, ErrorView, Field, Loading, Screen, Txt, s } from '../../components/ui'
import { api } from '../../lib/api'
import type { Offer } from '../../lib/buyer'
import { useI18n } from '../../lib/i18n'
import { cachedGet } from '../../lib/offline'
import { CROPS } from '../../lib/sos'
import { colors } from '../../lib/theme'

/** Screens 40 + 41: post daily capacity, list / pause / resume / close offers. */
export default function Offers() {
  const { t, lang } = useI18n()
  const [items, setItems] = useState<Offer[] | null>(null)
  const [err, setErr] = useState('')
  const [form, setForm] = useState({ crop: 'Tomato', A: '', B: '', C: '', cap: '', hours: '24' })
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    try { setItems((await cachedGet<Offer[]>('/api/v1/offers')).data); setErr('') } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [])
  useFocusEffect(useCallback(() => { load() }, [load]))
  const num = (v: string) => (v ? Number(v) : null)
  const post = async () => {
    setBusy(true); setErr('')
    try {
      await api('/api/v1/offers', { method: 'POST', body: { crop: form.crop, pricesPerKg: { A: num(form.A), B: num(form.B), C: num(form.C) }, capacityKg: Number(form.cap), validHours: Number(form.hours) } })
      setForm({ ...form, A: '', B: '', C: '', cap: '' }); await load()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const reply = async (o: Offer, accept: boolean) => {
    try { await api(`/api/v1/offers/${o.id}/counter/reply`, { method: 'POST', body: { accept } }); await load() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  const setStatus = async (o: Offer, status: string) => {
    try { await api(`/api/v1/offers/${o.id}`, { method: 'PATCH', body: { status } }); await load() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  return (
    <Screen>
      <Txt variant="title">{t.postCapacity}</Txt>
      <Card>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={form.crop === c.id} onPress={() => setForm({ ...form, crop: c.id })} />)}
        </View>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {(['A', 'B', 'C'] as const).map((g) => <View key={g} style={{ flex: 1 }}><Field label={`${g} ₹/${t.kg}`} keyboardType="decimal-pad" value={form[g]} onChangeText={(v) => setForm({ ...form, [g]: v.replace(/[^\d.]/g, '') })} /></View>)}
        </View>
        <Field label={t.capacity} keyboardType="number-pad" value={form.cap} onChangeText={(v) => setForm({ ...form, cap: v.replace(/\D/g, '') })} />
        <Field label={t.validFor} keyboardType="number-pad" value={form.hours} onChangeText={(v) => setForm({ ...form, hours: v.replace(/\D/g, '') })} />
        <Button title={t.postCapacity} busy={busy} onPress={post} disabled={!(form.A || form.B || form.C) || !(Number(form.cap) > 0)} />
      </Card>
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
      <Txt variant="h2">{t.offers}</Txt>
      {err && !items ? <ErrorView message={err} onRetry={load} /> : !items ? <Loading /> : items.length === 0 ? <Empty text={t.empty} /> : items.map((o) => (
        <Card key={o.id} style={o.status !== 'open' ? { opacity: 0.6 } : undefined}>
          <View style={[s.row, { justifyContent: 'space-between' }]}>
            <Txt variant="bold">{o.crop}</Txt><Txt variant="small">{o.status} · {new Date(o.validUntil).toLocaleString()}</Txt>
          </View>
          <Txt>{(['A', 'B', 'C'] as const).filter((g) => o.pricesPerKg[g] != null).map((g) => `${g} ₹${o.pricesPerKg[g]}`).join(' · ')}</Txt>
          <Txt variant="small">{o.remainingKg} / {o.capacityKg} {t.kg} {t.remaining}</Txt>
          {o.counter?.status === 'open' && <CounterBox o={o} onReply={(a) => reply(o, a)} />}
          {o.status !== 'closed' && (
            <View style={{ flexDirection: 'row', gap: 8 }}>
              <Button variant="ghost" title={o.status === 'open' ? t.pause : t.resume} onPress={() => setStatus(o, o.status === 'open' ? 'paused' : 'open')} style={{ flex: 1 }} />
              <Button variant="ghost" title={t.close} onPress={() => setStatus(o, 'closed')} style={{ flex: 1 }} />
            </View>
          )}
        </Card>
      ))}
    </Screen>
  )
}

type Counter = { status: string; caseNo?: string; note?: string | null; pricesPerKg: Record<string, number | null> }

function CounterBox({ o, onReply }: { o: Offer; onReply: (accept: boolean) => void }) {
  const { t } = useI18n()
  const c = o.counter as unknown as Counter
  return (
    <View style={{ gap: 6, padding: 12, borderRadius: 16, backgroundColor: colors.leaf50 }}>
      <Txt variant="bold">{t.counterAsk}{c.caseNo ? ` · ${c.caseNo}` : ''}</Txt>
      <Txt>{Object.entries(c.pricesPerKg).filter(([, v]) => v != null).map(([g, v]) => `${g} ₹${v}`).join(' · ')}</Txt>
      {!!c.note && <Txt variant="small">“{c.note}”</Txt>}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button title={t.acceptCounter} onPress={() => onReply(true)} style={{ flex: 1 }} />
        <Button variant="ghost" title={t.declineCounter} onPress={() => onReply(false)} style={{ flex: 1 }} />
      </View>
    </View>
  )
}
