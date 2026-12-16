import { useState } from 'react'
import { View } from 'react-native'
import { api } from '../lib/api'
import { rupees } from '../lib/farm'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'
import { Button, Card, Txt } from './ui'

type Row = { id: string; label: string; deltaNetPaise: number | null; verdict: string; why: string[]; result: { netPaise: number | null; feasible: boolean } }
type Sim = { disclaimer: string; current: { netPaise: number | null }; scenarios: Row[] }
type Grade = { A: number; B: number; C: number } | null

/** Farmer what-if: re-runs the real DARE planner on changed copies of today's inputs. Nothing is saved or booked. */
export function WhatIf({ caseId, grade }: { caseId: string; grade: Grade }) {
  const { t } = useI18n()
  const [sim, setSim] = useState<Sim | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const run = async () => {
    setBusy(true); setErr('')
    const scenarios: Record<string, unknown>[] = [{ label: t.wait12, waitHours: 12 }, { label: t.wait24, waitHours: 24 }]
    if (grade && grade.C > 0) {
      const move = Math.min(10, grade.C)
      scenarios.push({ label: t.sortBetter, gradeSplit: { A: grade.A + move, B: grade.B, C: grade.C - move } })
    }
    try { setSim(await api<Sim>(`/api/v1/cases/${caseId}/what-if`, { method: 'POST', body: { scenarios, includeDefaults: false } })) }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <Card>
      <Txt variant="h2">🔮 {t.whatIf}</Txt>
      <Txt variant="small">{t.whatIfSub}</Txt>
      {!sim && <Button variant="ghost" title={t.whatIf} busy={busy} onPress={run} />}
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
      {sim && <>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}><Txt>{t.todayLabel}</Txt><Txt variant="bold">{rupees(sim.current.netPaise)}</Txt></View>
        {sim.scenarios.map((r) => (
          <View key={r.id} style={{ borderTopWidth: 1, borderColor: colors.stone100, paddingTop: 8, gap: 2 }}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
              <Txt style={{ flex: 1 }}>{r.label}</Txt>
              <Txt variant="bold" style={{ color: r.verdict === 'better' ? colors.leaf700 : r.verdict === 'worse' ? colors.tomato700 : colors.stone500 }}>
                {r.deltaNetPaise == null ? '—' : `${r.deltaNetPaise >= 0 ? '+' : '−'}${rupees(Math.abs(r.deltaNetPaise))} ${r.deltaNetPaise >= 0 ? t.better : t.worse}`}
              </Txt>
            </View>
            {r.why.slice(0, 2).map((w, i) => <Txt key={i} variant="small">{w}</Txt>)}
          </View>))}
        <Txt variant="small">{sim.disclaimer}</Txt>
        <Button variant="ghost" title={t.retry} busy={busy} onPress={run} />
      </>}
    </Card>
  )
}
