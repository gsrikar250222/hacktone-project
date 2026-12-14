import { useState } from 'react'
import { Pressable, View } from 'react-native'
import type { RescueCase, RescuePlan } from '@harvest/shared'
import { inr } from '../lib/api'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'
import { Card, Txt, s } from './ui'

const TYPE_EMOJI: Record<string, string> = { retail: '🛒', processor: '🏭', hotel: '🍽️', storage: '❄️', mandi: '⚖️', exporter: '🚢' }

export function PlanHero({ plan }: { plan: RescuePlan }) {
  const { t } = useI18n()
  return (
    <Card style={{ backgroundColor: colors.soil900, borderColor: colors.soil900 }}>
      <Txt variant="label" style={{ color: '#ffffffaa' }}>{t.youEarn}</Txt>
      <Txt variant="title" style={{ color: colors.white, fontSize: 40, lineHeight: 48 }}>{inr(plan.net)}</Txt>
      <View style={[s.row, { justifyContent: 'space-between' }]}>
        <Txt style={{ color: '#ffffffaa' }}>{t.mandiOnly}: {inr(plan.baseline)}</Txt>
        <View style={{ backgroundColor: colors.leaf500, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 4 }}>
          <Txt variant="bold" style={{ color: colors.white }}>+{inr(plan.extra)} ({plan.upliftPct}%)</Txt>
        </View>
      </View>
    </Card>
  )
}

export function PlanLines({ plan, caseData }: { plan: RescuePlan; caseData: RescueCase }) {
  const { t } = useI18n()
  const [why, setWhy] = useState(false)
  const snap = plan.inputsSnapshot as { computedAt?: string; costSettings?: { handlingPerKg: number; transportBase: number; transportPerKm: number } }
  return (
    <View style={{ gap: 12 }}>
      {plan.lines.map((l, i) => (
        <Card key={l.buyerId} delay={i * 80}>
          <View style={[s.row, { justifyContent: 'space-between' }]}>
            <Txt variant="bold" style={{ flex: 1 }}>{TYPE_EMOJI[l.buyerType] ?? '🏢'} {l.buyerName}</Txt>
            <Txt variant="h2" style={{ color: colors.leaf700 }}>{inr(l.net)}</Txt>
          </View>
          <Txt variant="small">{l.kg.toLocaleString('en-IN')} {t.kg} · {l.km} {t.km} · ~{l.travelH} {t.hours}</Txt>
          {l.items.map((it) => (
            <View key={it.grade} style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="small">{it.grade}: {it.kg} {t.kg} × ₹{it.price}{t.perKg}</Txt>
              <Txt variant="small">{t.gross} {inr(it.gross)} − {t.transport} {inr(it.transport)} − {t.handling} {inr(it.handling)}</Txt>
            </View>
          ))}
        </Card>
      ))}
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: why }} onPress={() => setWhy(!why)}>
        <Card>
          <Txt variant="bold">❓ {t.why}</Txt>
          {why && (
            <View style={{ gap: 8 }}>
              <Txt>{t.whyBody}</Txt>
              {snap.costSettings && <Txt variant="small">{t.transport}: ₹{snap.costSettings.transportBase} + ₹{snap.costSettings.transportPerKm}/km {t.perKg} · {t.handling}: ₹{snap.costSettings.handlingPerKg}{t.perKg}</Txt>}
              {caseData.baselineSource && 'market' in caseData.baselineSource && (
                <Txt variant="small">{t.baselineFrom}: {String(caseData.baselineSource.market)} ₹{Number(caseData.baselineSource.modalPricePerQuintal) / 100}{t.perKg} ({String(caseData.baselineSource.date).slice(0, 10)})</Txt>
              )}
              {plan.rejected.length > 0 && <Txt variant="label">{t.notPicked}</Txt>}
              {plan.rejected.map((r) => <Txt key={r.buyerId} variant="small">✕ {r.buyerName}: {r.reason}</Txt>)}
              {snap.computedAt && <Txt variant="small">{t.planVersion} {plan.version} · {new Date(snap.computedAt).toLocaleString()}</Txt>}
            </View>
          )}
        </Card>
      </Pressable>
    </View>
  )
}
