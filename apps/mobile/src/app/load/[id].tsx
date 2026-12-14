import { router, useLocalSearchParams } from 'expo-router'
import { Image } from 'expo-image'
import { useCallback, useEffect, useState } from 'react'
import { View } from 'react-native'
import { Button, Card, Chip, ErrorView, Field, GradeBar, Loading, Screen, Txt, s } from '../../components/ui'
import { api, inr } from '../../lib/api'
import type { Load } from '../../lib/buyer'
import { useI18n } from '../../lib/i18n'
import { colors } from '../../lib/theme'

/** Screens 37 + 42: load detail, confirm / cancel with reason, receive with quality check and partial rejection. */
export default function LoadDetail() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const { t } = useI18n()
  const [l, setL] = useState<Load | null>(null)
  const [err, setErr] = useState('')
  const [mode, setMode] = useState<'view' | 'cancel' | 'receive'>('view')
  const [reason, setReason] = useState('')
  const [kg, setKg] = useState('')
  const [ok, setOk] = useState(true)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => {
    try { const all = await api<Load[]>('/api/v1/loads'); const x = all.find((y) => y.id === id) ?? null; setL(x); setKg(String(x?.kg ?? '')); setErr(x ? '' : 'Not found') }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [id])
  useEffect(() => { load() }, [load])
  const act = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(''); try { await fn(); setMode('view'); await load() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) } }

  if (err && !l) return <Screen><ErrorView message={err} onRetry={load} /></Screen>
  if (!l) return <Loading />
  const activeLoad = ['assigned', 'picked_up'].includes(l.status)
  const gross = l.items.reduce((a, x) => a + x.gross, 0)
  const g = l.aiGrade as { A: number; B: number; C: number; model?: string; confidence?: number } | null
  return (
    <Screen>
      <Button variant="ghost" title={`← ${t.back}`} onPress={() => router.back()} />
      <Txt variant="title">{l.caseNo}</Txt>
      <Card>
        <Txt variant="h2">{l.crop} · {l.kg} {t.kg}</Txt>
        <Txt variant="small">{l.village} · {l.status.replace(/_/g, ' ')}{l.eta ? ` · ${t.eta} ${new Date(l.eta).toLocaleString()}` : ''}</Txt>
        {l.items.map((x) => <View key={x.grade} style={[s.row, { justifyContent: 'space-between' }]}><Txt>{x.grade}: {x.kg} {t.kg} × ₹{x.price}</Txt><Txt variant="bold">{inr(x.gross)}</Txt></View>)}
        <Txt variant="bold">= {inr(gross)}</Txt>
      </Card>
      {g && (
        <Card>
          <Txt variant="h2">{t.qualityReport}</Txt>
          <GradeBar A={g.A} B={g.B} C={g.C} />
          <Txt variant="small">A {g.A}% · B {g.B}% · C {g.C}%{g.model ? ` · ${g.model}` : ''}{g.confidence != null ? ` · ${Math.round(g.confidence * 100)}%` : ''}</Txt>
          {l.spoilageDeadline && <Txt variant="small">⏱ {Math.max(0, Math.round((new Date(l.spoilageDeadline).getTime() - Date.now()) / 36e5))} {t.hoursLeft}</Txt>}
          <View style={{ flexDirection: 'row', gap: 8 }}>{l.photos.slice(0, 3).map((p) => <Image key={p} source={{ uri: p }} style={{ flex: 1, aspectRatio: 1, borderRadius: 12 }} />)}</View>
        </Card>
      )}
      {l.deliveryProof && <Card><Txt variant="bold">✓ {l.deliveryProof.receivedKg} {t.kg}</Txt>{l.deliveryProof.note && <Txt variant="small">{l.deliveryProof.note}</Txt>}</Card>}

      {activeLoad && mode === 'view' && (
        <>
          {!l.buyerConfirmed && l.status === 'assigned' && (
            <>
              {l.confirmBy && <Txt variant="small">{t.confirmBy} {new Date(l.confirmBy).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</Txt>}
              <Button variant="secondary" title={`✓ ${t.confirm}`} busy={busy} onPress={() => act(() => api(`/api/v1/loads/${l.id}/confirm`, { method: 'POST' }))} />
            </>
          )}
          {l.status === 'assigned' && l.buyerConfirmed && <Txt variant="small">{t.waitingPickup}</Txt>}
          {/* Receipt is recorded only after FPO staff weighed the load at pickup */}
          {l.status === 'picked_up' && <Button title={`📦 ${t.receive}`} variant="danger" onPress={() => setMode('receive')} />}
          {l.status === 'assigned' && <Button variant="ghost" title={t.cancelLoad} onPress={() => setMode('cancel')} />}
        </>
      )}
      {mode === 'cancel' && (
        <Card>
          <Field label={t.cancelReason} value={reason} onChangeText={setReason} multiline />
          <Txt variant="small">{t.cancelWarn}</Txt>
          <Button title={t.cancelLoad} busy={busy} disabled={reason.trim().length < 3}
            onPress={() => act(() => api(`/api/v1/loads/${l.id}/cancel`, { method: 'POST', body: { reason } }))} />
          <Button variant="ghost" title={t.back} onPress={() => setMode('view')} />
        </Card>
      )}
      {mode === 'receive' && (
        <Card>
          <Field label={`${t.receivedKg} (max ${l.kg})`} keyboardType="number-pad" value={kg} onChangeText={(v) => setKg(v.replace(/[^\d.]/g, ''))} />
          <Chip label={`${ok ? '✓ ' : ''}${t.gradeOk}`} selected={ok} onPress={() => setOk(!ok)} />
          <Field label={t.deliveryNote} value={note} onChangeText={setNote} />
          <Button variant="secondary" title={t.receive} busy={busy} disabled={!(Number(kg) >= 0 && Number(kg) <= l.kg)}
            onPress={() => act(() => api(`/api/v1/shipments/${l.id}/deliver`, { method: 'POST', body: { receivedKg: Number(kg), gradeOk: ok, note: note || null } }))} />
          <Button variant="ghost" title={t.back} onPress={() => setMode('view')} />
        </Card>
      )}
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
    </Screen>
  )
}
