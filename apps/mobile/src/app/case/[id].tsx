import { router, useLocalSearchParams } from 'expo-router'
import { useCallback, useEffect, useRef, useState } from 'react'
import { View } from 'react-native'
import type { CaseDetail } from '@harvest/shared'
import { LotHistory } from '../../components/LotHistory'
import { WhatIf } from '../../components/WhatIf'
import { PlanHero, PlanLines } from '../../components/PlanView'
import { Button, Card, ErrorView, Field, GradeBar, Loading, Radar, Screen, Txt, s } from '../../components/ui'
import { ApiError, api, inr, newActionId } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { cache, cachedGet } from '../../lib/offline'
import { colors } from '../../lib/theme'
import { useRealtime } from '../../lib/realtime'

/** One rescue case: searching → plan (or no plan) → accepted → deliveries & payments. */
export default function CaseScreen() {
  const { id, plan: makePlan } = useLocalSearchParams<{ id: string; plan?: string }>()
  const { t } = useI18n()
  const [d, setD] = useState<CaseDetail | null>(null)
  const [err, setErr] = useState('')
  const [searching, setSearching] = useState(makePlan === '1')
  const [busy, setBusy] = useState(false)
  const planned = useRef(false)
  const [live, setLive] = useState('')

  const load = useCallback(async () => {
    try { const { data } = await cachedGet<CaseDetail>(`/api/v1/cases/${id}`); setD(data); setErr('') }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }, [id])

  useEffect(() => {
    (async () => {
      if (makePlan === '1' && !planned.current) {
        planned.current = true
        const started = Date.now()
        try { await api(`/api/v1/cases/${id}/plan`, { method: 'POST' }) } catch (e) { if (!(e instanceof ApiError && e.status === 409)) setErr(e instanceof Error ? e.message : String(e)) }
        await new Promise((r) => setTimeout(r, Math.max(0, 1800 - (Date.now() - started)))) // let the radar breathe
        setSearching(false)
      }
      await load()
    })()
  }, [id, makePlan, load])

  // Realtime: a buyer cancels or a better offer arrives → reload and say so (target: < 5 s end to end).
  useRealtime((e) => {
    if (e.data?.caseId !== id) return
    if (e.event === 'buyer.cancelled') setLive(`${t.buyerCancelled} ${String(e.data.buyerName ?? '')} · ${t.replanning}`)
    if (e.event === 'plan.updated' || e.event === 'shipment.updated') { if (e.event === 'plan.updated') setLive((x) => x || t.planChanged); load() }
  }, id)

  const accept = async (version: number) => {
    setBusy(true)
    try { await api(`/api/v1/cases/${id}/plans/${version}/accept`, { method: 'POST' }); await cache.set(`/api/v1/cases/${id}`, null); await load() }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); await load() }
    finally { setBusy(false) }
  }
  // Farmer-side handover and payment actions; each carries an Idempotency-Key so a retry on a bad network is safe.
  const act = async (path: string, body?: Record<string, unknown>) => {
    setBusy(true)
    try { await api(path, { method: 'POST', body, idempotencyKey: newActionId() }); await cache.set(`/api/v1/cases/${id}`, null); await load() }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
    finally { setBusy(false) }
  }
  const replan = async () => {
    setSearching(true)
    try { await api(`/api/v1/cases/${id}/plan`, { method: 'POST' }) } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
    setSearching(false); await load()
  }

  if (searching) return (
    <Screen scroll={false} style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
      <Radar /><Txt variant="h2" style={{ textAlign: 'center' }}>{t.searching}</Txt>
    </Screen>
  )
  if (err && !d) return <Screen><ErrorView message={err} onRetry={load} /></Screen>
  if (!d) return <Loading />

  const c = d.case
  const plan = c.activePlan
  const accepted = d.plans.find((p) => p.status === 'accepted' && p.id === c.activePlanId) ?? null
  const proposed = plan && plan.status === 'proposed' ? plan : null
  const prevAccepted = proposed ? d.plans.find((p) => p.status === 'accepted') : null
  const activeShips = d.shipments.filter((x) => x.status !== 'cancelled')
  const hoursLeft = c.spoilageDeadline ? Math.max(0, Math.round((new Date(c.spoilageDeadline).getTime() - Date.now()) / 36e5)) : null

  return (
    <Screen>
      <View style={[s.row, { justifyContent: 'space-between' }]}>
        <Button variant="ghost" title={`← ${t.back}`} onPress={() => (router.canGoBack() ? router.back() : router.replace('/home'))} style={{ minHeight: 48 }} />
        <Txt variant="label">{t.caseNo} {c.caseNo}</Txt>
      </View>
      <Card>
        <Txt variant="h2">{c.crop} · {c.qtyKg.toLocaleString('en-IN')} {t.kg}</Txt>
        <Txt variant="small">{t.reasons[c.reason]} · {t.status[c.status]}{hoursLeft != null ? ` · ⏱ ${hoursLeft} ${t.hoursLeft}` : ''}</Txt>
        {c.aiGrade && <GradeBar A={c.aiGrade.A} B={c.aiGrade.B} C={c.aiGrade.C} />}
        {c.verification && <Txt variant="small" style={{ color: c.verification.status === 'approved' ? colors.leaf700 : c.verification.status === 'pending' ? colors.stone500 : colors.tomato700 }}>
          {t.fpoCheck}: {t.verification[c.verification.status as keyof typeof t.verification] ?? String(c.verification.status)}</Txt>}
      </Card>
      {c.verification?.status === 'correction_requested' && <Correction caseId={String(id)} v={c.verification as unknown as Fix} onDone={load} />}

      {!!live && <Card style={{ backgroundColor: colors.tomato100, borderColor: colors.tomato500 }}><Txt variant="bold">🔔 {live}</Txt></Card>}
      {prevAccepted && proposed && (
        <Card style={{ borderColor: colors.tomato500, borderWidth: 2 }}>
          <Txt variant="h2" style={{ color: colors.tomato600 }}>⚠️ {t.buyerCancelled}</Txt>
          <Txt>{t.newPlan}: {inr(prevAccepted.net)} → {inr(proposed.net)}</Txt>
          {diff(prevAccepted, proposed).map((line) => <Txt key={line} variant="small">{line}</Txt>)}
        </Card>
      )}

      {c.status === 'draft' && <Card><Txt variant="bold">{t.noPrices}</Txt><Button variant="ghost" title={t.retry} onPress={replan} /></Card>}

      {plan && !plan.feasible && (
        <Card>
          <Txt variant="h2">{t.noPlan}</Txt>
          <Txt>{t.noPlanSub}</Txt>
          {c.baselineSource && 'market' in c.baselineSource && (
            <Txt variant="bold">⚖️ {String(c.baselineSource.market)}: ~{inr(c.baselinePricePerKg)}{t.perKg} = {inr(plan.baseline)}</Txt>
          )}
          {plan.rejected.map((r) => <Txt key={r.buyerId} variant="small">✕ {r.buyerName}: {r.reason}</Txt>)}
          <Button variant="ghost" title={t.retry} onPress={replan} />
        </Card>
      )}

      {plan && plan.feasible && (
        <>
          <PlanHero plan={plan} />
          {proposed && <Button title={`✓ ${t.accept}`} variant="secondary" onPress={() => accept(proposed.version)} busy={busy} />}
          <PlanLines plan={plan} caseData={c} />
        </>
      )}
      {!accepted && c.aiGrade && ['searching', 'plan_ready', 'no_feasible_plan'].includes(c.status) && (
        <WhatIf caseId={String(id)} grade={{ A: Number(c.aiGrade.A), B: Number(c.aiGrade.B), C: Number(c.aiGrade.C) }} />
      )}

      {accepted && activeShips.length > 0 && (
        <Card>
          <Txt variant="h2">🚚 {t.deliveries}</Txt>
          {activeShips.map((x) => {
            const pay = d.payments.find((p) => p.shipmentId === x.id)
            return (
              <View key={x.id} style={{ paddingVertical: 8, borderTopWidth: 1, borderColor: colors.stone100, gap: 2 }}>
                <View style={[s.row, { justifyContent: 'space-between' }]}>
                  <Txt variant="bold" style={{ flex: 1 }}>{x.buyerName}</Txt><Txt variant="small">{x.status.replace(/_/g, ' ')}</Txt>
                </View>
                <Txt variant="small">{x.kg} {t.kg}{x.eta ? ` · ${t.eta} ${new Date(x.eta).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : ''}{pay ? ` · ₹ ${pay.status}` : ''}</Txt>
                {x.status === 'delivered' && x.handoverStatus === 'awaiting_ack' && (
                  <>
                    <Txt variant="small">{x.deliveryProof ? `${x.buyerName}: ${x.deliveryProof.receivedKg} ${t.kg}` : ''}</Txt>
                    <Button title={`✓ ${t.agreeReceipt}`} variant="secondary" busy={busy} onPress={() => act(`/api/v1/shipments/${x.id}/acknowledge`)} />
                    <Button title={t.reportProblem} variant="ghost" busy={busy}
                      onPress={() => act(`/api/v1/shipments/${x.id}/disputes`, { reason: 'other', note: t.problemNote })} />
                  </>
                )}
                {pay && pay.status === 'paid' && <Button title={`🧾 ${t.receipt}`} variant="ghost" onPress={() => router.push(`/receipt/${pay.id}`)} />}
                {pay && pay.status === 'claimed' && (
                  <>
                    <Button title={`₹ ${t.moneyReceived}`} variant="secondary" busy={busy} onPress={() => act(`/api/v1/payments/${pay.id}/confirm-received`)} />
                    <Button title={t.moneyNotReceived} variant="ghost" busy={busy} onPress={() => act(`/api/v1/payments/${pay.id}/not-received`, { note: t.moneyNotReceived })} />
                  </>
                )}
              </View>
            )
          })}
        </Card>
      )}
      {accepted && <LotHistory caseId={String(id)} refreshKey={d} />}
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
    </Screen>
  )
}

function diff(a: CaseDetail['plans'][number], b: CaseDetail['plans'][number]) {
  const kg = (p: typeof a) => Object.fromEntries(p.lines.map((l) => [l.buyerName, l.kg]))
  const ka = kg(a), kb = kg(b)
  const names = [...new Set([...Object.keys(ka), ...Object.keys(kb)])]
  return names.filter((n) => ka[n] !== kb[n]).map((n) => `${n}: ${ka[n] ?? 0} → ${kb[n] ?? 0} kg`)
}

type Fix = { reason?: string; fields?: string[] }
const EDITABLE: Record<string, 'number' | 'text'> = { qtyKg: 'number', variety: 'text', harvestDate: 'text', readyFrom: 'text',
  expectedPricePerKg: 'number', minPricePerKg: 'number', notes: 'text' }

/** The FPO asked for corrections: show their reason, let the farmer change only those details, confirm and resend. */
function Correction({ caseId, v, onDone }: { caseId: string; v: Fix; onDone: () => void }) {
  const { t } = useI18n()
  const fields = (v.fields ?? []).filter((f) => f in EDITABLE)
  const other = (v.fields ?? []).filter((f) => !(f in EDITABLE))
  const [vals, setVals] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const send = async () => {
    setBusy(true); setMsg('')
    const body: Record<string, unknown> = { confirmed: true }
    for (const f of fields) if (vals[f]) body[f] = EDITABLE[f] === 'number' ? Number(vals[f]) : vals[f]
    try { await api(`/api/v1/cases/${caseId}`, { method: 'PATCH', body }); await cache.set(`/api/v1/cases/${caseId}`, null); onDone() }
    catch (e) { setMsg(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <Card style={{ borderColor: colors.tomato500, borderWidth: 2 }}>
      <Txt variant="h2" style={{ color: colors.tomato600 }}>{t.verification.correction_requested}</Txt>
      {!!v.reason && <Txt>“{v.reason}”</Txt>}
      {fields.map((f) => (
        <Field key={f} label={f === 'qtyKg' ? t.qty : f === 'variety' ? t.variety : f === 'harvestDate' ? `${t.harvestDate} (YYYY-MM-DD)`
          : f === 'readyFrom' ? `${t.readyFrom} (YYYY-MM-DD)` : f === 'expectedPricePerKg' ? t.expectedPrice : f === 'minPricePerKg' ? `🔒 ${t.minPrice}` : t.notes}
          keyboardType={EDITABLE[f] === 'number' ? 'decimal-pad' : 'default'} value={vals[f] ?? ''} onChangeText={(x) => setVals({ ...vals, [f]: x })} />
      ))}
      {other.length > 0 && <Txt variant="small">{t.callFpo}: {other.join(', ')}</Txt>}
      {!!msg && <Txt style={{ color: colors.tomato700 }}>{msg}</Txt>}
      <Button title={`✓ ${t.fixListing}`} busy={busy} onPress={send} disabled={fields.length > 0 && !fields.some((f) => vals[f])} />
    </Card>
  )
}
