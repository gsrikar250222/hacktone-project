import { router, useFocusEffect } from 'expo-router'
import { useCallback, useState } from 'react'
import { Pressable, View } from 'react-native'
import { Button, Card, Chip, Empty, ErrorView, Field, Loading, Screen, Txt, s } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { rupees, saveFarmRecord, useFarm } from '../../lib/farm'
import { useI18n } from '../../lib/i18n'
import { colors } from '../../lib/theme'

const CATS = ['seed', 'fertilizer', 'pesticide', 'labour', 'irrigation', 'machinery', 'transport', 'packaging', 'land_lease', 'storage', 'other']
const today = () => new Date().toISOString().slice(0, 10)

/** Farm money: actual profit from the ledger, estimates apart, and costs the farmer adds (works offline). */
export default function Farm() {
  const { t } = useI18n()
  const { me } = useAuth()
  const { data, error, loading, fromCache, savedAt, queue, reload } = useFarm()
  useFocusEffect(useCallback(() => { reload() }, [reload]))
  const [form, setForm] = useState({ category: 'seed', amount: '', spentOn: today(), crop: me?.farmer?.crops?.[0] ?? 'Tomato', note: '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  const add = async () => {
    setBusy(true); setMsg('')
    const body = { category: form.category, amountPaise: Math.round(Number(form.amount) * 100), spentOn: form.spentOn, crop: form.crop, note: form.note || null }
    const sent = await saveFarmRecord('expense', '/api/v1/farm/expenses', body, `${t.cats[form.category]} ${form.amount}`)
    setMsg(sent ? t.savedOnline : t.savedOffline)
    setForm({ ...form, amount: '', note: '' })
    setBusy(false)
    reload()
  }
  const remove = async (id: string) => { try { await api(`/api/v1/farm/expenses/${id}`, { method: 'DELETE' }); reload() } catch (e) { setMsg(e instanceof Error ? e.message : String(e)) } }

  if (loading && !data) return <Loading />
  const p = data?.profit
  return (
    <Screen>
      <Txt variant="title">{t.farmMoney}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Chip label={`🗓 ${t.harvestCalendar}`} role="button" onPress={() => router.push('/harvest')} />
        <Chip label={`📊 ${t.myPerformance}`} role="button" onPress={() => router.push('/performance')} />
        <Chip label={`🔄 ${t.syncStatus}${queue.length ? ` (${queue.length})` : ''}`} role="button" onPress={() => router.push('/sync')} />
      </View>
      {fromCache && savedAt && <Txt variant="small">📴 {t.offlineShort} · {t.lastSynced}: {new Date(savedAt).toLocaleString()}</Txt>}
      {error && !data ? <ErrorView message={error} onRetry={reload} /> : p && <>
        <Card>
          <Txt variant="label">{t.actual}</Txt>
          <Row k={t.earned} v={rupees(p.actual.settledNetPaise)} />
          <Row k={t.received} v={rupees(p.actual.receivedPaise)} />
          <Row k={t.stillOwed} v={rupees(p.actual.stillOwedPaise)} />
          <Row k={t.spent} v={rupees(p.actual.expensesPaise)} />
          <View style={[s.row, { justifyContent: 'space-between', borderTopWidth: 1, borderColor: colors.stone200, paddingTop: 8 }]}>
            <Txt variant="h2">{t.profit}</Txt>
            <Txt variant="h2" style={{ color: p.actual.profitPaise >= 0 ? colors.leaf700 : colors.tomato700 }}>{rupees(p.actual.profitPaise)}</Txt>
          </View>
          {p.actual.breakEvenPerKgPaise != null && <Txt variant="small">{t.breakEven}: ₹{(p.actual.breakEvenPerKgPaise / 100).toFixed(2)}{t.perKg} · {p.actual.soldKg.toLocaleString('en-IN')} {t.kg}</Txt>}
        </Card>
        {p.estimate.loads > 0 && <Card style={{ borderStyle: 'dashed', borderWidth: 1, borderColor: colors.sun400 }}>
          <Txt variant="label">{t.estimate}</Txt>
          <Row k={`${p.estimate.loads} × ${t.loads}`} v={rupees(p.estimate.netPaise)} />
        </Card>}
      </>}

      <Card>
        <Txt variant="h2">{t.addExpense}</Txt>
        <Txt variant="label">{t.category}</Txt>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
          {CATS.map((c) => <Chip key={c} label={t.cats[c]} selected={form.category === c} onPress={() => setForm({ ...form, category: c })} />)}
        </View>
        <Field label={t.amount} keyboardType="decimal-pad" value={form.amount} onChangeText={(v) => setForm({ ...form, amount: v.replace(/[^\d.]/g, '') })} />
        <Field label={t.date} value={form.spentOn} onChangeText={(v) => setForm({ ...form, spentOn: v })} />
        <Field label={t.crop} value={form.crop} onChangeText={(v) => setForm({ ...form, crop: v })} />
        <Button title={t.save} busy={busy} disabled={!(Number(form.amount) > 0) || !/^\d{4}-\d{2}-\d{2}$/.test(form.spentOn) || form.crop.length < 2} onPress={add} />
        {!!msg && <View accessibilityLiveRegion="polite"><Txt style={{ color: colors.leaf700 }}>{msg}</Txt></View>}
      </Card>

      {data && (data.expenses.length === 0 ? <Empty text={t.noExpenses} /> : data.expenses.slice(0, 30).map((e) => (
        <Card key={e.id}>
          <View style={[s.row, { justifyContent: 'space-between' }]}>
            <View style={{ flex: 1 }}><Txt variant="bold">{t.cats[e.category] ?? e.category} · {rupees(e.amountPaise)}</Txt><Txt variant="small">{e.spentOn} · {e.crop}{e.caseNo ? ` · ${e.caseNo}` : ''}</Txt></View>
            <Pressable accessibilityRole="button" accessibilityLabel={`${t.remove} ${e.category}`} onPress={() => remove(e.id)} style={{ padding: 12 }}><Txt>🗑</Txt></Pressable>
          </View>
        </Card>)))}
    </Screen>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  return <View style={[s.row, { justifyContent: 'space-between' }]}><Txt>{k}</Txt><Txt variant="bold">{v}</Txt></View>
}
