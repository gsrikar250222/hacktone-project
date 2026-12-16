import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Empty, ErrorView, Field, Loading, Screen, Txt, s } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { saveFarmRecord, useFarm, type Harvest } from '../lib/farm'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'

const iso = (d: Date) => d.toISOString().slice(0, 10)
const plus = (n: number) => iso(new Date(Date.now() + n * 86_400_000))
const DATE = /^\d{4}-\d{2}-\d{2}$/

/** Smart harvest calendar: plan a harvest window; the suggested day avoids days when many FPO lots land at once. */
export default function HarvestScreen() {
  const { t } = useI18n()
  const { me } = useAuth()
  const { data, error, loading, reload } = useFarm()
  const [f, setF] = useState({ crop: me?.farmer?.crops?.[0] ?? 'Tomato', kg: '', from: plus(1), to: plus(7) })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const save = async () => {
    setBusy(true); setMsg('')
    const sent = await saveFarmRecord('harvest', '/api/v1/farm/harvests',
      { crop: f.crop, expectedQtyKg: Number(f.kg), windowStart: f.from, windowEnd: f.to }, `${f.crop} ${f.kg} kg`)
    setMsg(sent ? t.savedOnline : t.savedOffline); setBusy(false); setF({ ...f, kg: '' }); reload()
  }
  const done = async (h: Harvest) => {
    try { await api(`/api/v1/farm/harvests/${h.id}`, { method: 'PATCH', body: { status: 'harvested', harvestedOn: iso(new Date()) } }); reload() }
    catch (e) { setMsg(e instanceof Error ? e.message : String(e)) }
  }
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      <Txt variant="title">{t.harvestCalendar}</Txt>
      <Card>
        <Txt variant="h2">{t.planHarvest}</Txt>
        <Field label={t.crop} value={f.crop} onChangeText={(v) => setF({ ...f, crop: v })} />
        <Field label={t.expectedKg} keyboardType="number-pad" value={f.kg} onChangeText={(v) => setF({ ...f, kg: v.replace(/\D/g, '') })} />
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <View style={{ flex: 1 }}><Field label={t.windowFrom} value={f.from} onChangeText={(v) => setF({ ...f, from: v })} /></View>
          <View style={{ flex: 1 }}><Field label={t.windowTo} value={f.to} onChangeText={(v) => setF({ ...f, to: v })} /></View>
        </View>
        <Button title={t.save} busy={busy} onPress={save}
          disabled={!(Number(f.kg) > 0) || !DATE.test(f.from) || !DATE.test(f.to) || f.to < f.from || f.crop.length < 2} />
        {!!msg && <View accessibilityLiveRegion="polite"><Txt style={{ color: colors.leaf700 }}>{msg}</Txt></View>}
      </Card>
      {loading && !data ? <Loading /> : error && !data ? <ErrorView message={error} onRetry={reload} />
        : !data || data.harvests.length === 0 ? <Empty text={t.noHarvests} /> : data.harvests.map((h) => (
          <Card key={h.id}>
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="bold">{h.crop} · {h.expectedQtyKg.toLocaleString('en-IN')} {t.kg}</Txt>
              <Txt variant="small">{h.status}</Txt>
            </View>
            <Txt variant="small">{h.windowStart} → {h.windowEnd}</Txt>
            {h.advice?.recommended && <>
              <Txt variant="label">{t.bestDay}: <Txt variant="bold">{h.advice.recommended.date}</Txt></Txt>
              {h.advice.recommended.why.map((w, i) => <Txt key={i} variant="small">• {w}</Txt>)}
            </>}
            {h.advice?.sellBy && <Txt variant="small">⏱ {t.sellBy}: {new Date(h.advice.sellBy.inShade).toLocaleString()} ({t.inShade}) · {new Date(h.advice.sellBy.inSun).toLocaleString()} ({t.inSun})</Txt>}
            {h.advice && <Txt variant="small">📈 {t.mandiTrend}: {t.trend[h.advice.mandiTrend.direction] ?? h.advice.mandiTrend.direction}{h.advice.mandiTrend.market ? ` · ${h.advice.mandiTrend.market}` : ''}</Txt>}
            {h.advice && <Txt variant="small" style={{ color: colors.stone400 }}>{h.advice.basis}</Txt>}
            {h.status === 'planned' && <Button variant="ghost" title={`✓ ${t.markHarvested}`} onPress={() => done(h)} />}
          </Card>))}
    </Screen>
  )
}
