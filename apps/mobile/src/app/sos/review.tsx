import NetInfo from '@react-native-community/netinfo'
import { Image } from 'expo-image'
import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Steps } from '../../components/Steps'
import { Button, Card, GradeBar, Screen, Txt, s } from '../../components/ui'
import { ApiError, api, newActionId } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { sosQueue } from '../../lib/offline'
import { CROPS, spoilageHours, useSos } from '../../lib/sos'
import { colors } from '../../lib/theme'
import { speak } from '../../lib/voice'

/** Listing step 4: everything on one screen, each section with Edit. Nothing is sent until "Confirm and send". */
export default function Review() {
  const { t, lang } = useI18n()
  const { me } = useAuth()
  const { draft, reset } = useSos()
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const crop = CROPS.find((c) => c.id === draft.crop)
  const or = (v: string | number | null | undefined, suffix = '') => (v === null || v === undefined || v === '' ? t.notGiven : `${v}${suffix}`)
  const farm = me?.farmer?.location.coordinates

  const submit = async () => {
    setBusy(true); setMsg('')
    const current: Record<string, string | number | null> = {
      crop: draft.crop, qtyKg: Number(draft.qtyKg), reason: draft.reason, variety: draft.variety || null,
      harvestDate: draft.harvestDate, readyFrom: draft.readyFrom, packaging: draft.packaging,
      expectedPricePerKg: draft.expectedPrice ? Number(draft.expectedPrice) : null, minPricePerKg: draft.minPrice ? Number(draft.minPrice) : null,
    }
    const extraction = Object.keys(draft.voiceFields).length ? {
      provider: 'rules-v1',
      fields: Object.fromEntries(Object.entries(draft.voiceFields).map(([k, v]) => [k, { evidence: v.evidence, editedByFarmer: String(current[k] ?? '') !== String(v.value) }])),
    } : null
    const body = {
      crop: draft.crop, qtyKg: Number(draft.qtyKg), reason: draft.reason, lat: draft.lat, lng: draft.lng,
      ripeness: draft.ripeness, shade: draft.shade, transcript: draft.transcript || null, grade: draft.grade,
      voiceToken: draft.voiceToken, photoTokens: draft.photos.filter((p) => p.token).map((p) => p.token as string),
      variety: draft.variety || null, harvestDate: draft.harvestDate, readyFrom: draft.readyFrom, packaging: draft.packaging,
      expectedPricePerKg: current.expectedPricePerKg, minPricePerKg: current.minPricePerKg, notes: draft.notes || null,
      extraction, confirmed: true, clientDraftId: newActionId(),
    }
    const queue = async () => { await sosQueue.add(body); reset(); setMsg(t.queued); speak(t.queued, lang); setTimeout(() => router.replace('/home'), 1500) }
    try {
      if ((await NetInfo.fetch()).isConnected === false) return await queue()
      const c = await api<{ id: string }>('/api/v1/cases', { method: 'POST', body, idempotencyKey: `case-${body.clientDraftId}` })
      reset()
      router.replace(`/case/${c.id}?plan=1`)
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) await queue()
      else setMsg(e instanceof Error ? e.message : String(e))
    } finally { setBusy(false) }
  }

  const Section = ({ title, to, children }: { title: string; to: string; children: React.ReactNode }) => (
    <Card>
      <View style={[s.row, { justifyContent: 'space-between' }]}>
        <Txt variant="h2">{title}</Txt>
        <Button variant="ghost" title={t.edit} onPress={() => router.navigate(to as never)} style={{ minWidth: 90 }} />
      </View>
      {children}
    </Card>
  )
  const Row = ({ k, v }: { k: string; v: string }) => (
    <View style={[s.row, { justifyContent: 'space-between', gap: 12 }]}><Txt variant="small">{k}</Txt><Txt variant="bold" style={{ flexShrink: 1, textAlign: 'right' }}>{v}</Txt></View>
  )

  return (
    <Screen>
      <Steps step={4} title={t.review} />
      <Txt variant="small">{t.reviewHint}</Txt>
      <Card>
        <Txt variant="label">{t.farmer}</Txt>
        <Txt variant="bold">{me?.user.name || '—'} · {me?.farmer?.village}{me?.farmer?.district ? `, ${me.farmer.district}` : ''}</Txt>
      </Card>
      <Section title={t.crop} to="/sos/details">
        <Row k={t.crop} v={`${crop?.emoji ?? ''} ${lang === 'te' ? crop?.te ?? draft.crop : draft.crop}`} />
        <Row k={t.variety} v={or(draft.variety)} />
        <Row k={t.qty} v={`${Number(draft.qtyKg).toLocaleString('en-IN')} ${t.kg}`} />
        <Row k={t.reason} v={t.reasons[draft.reason]} />
        <Row k={t.harvestDate} v={or(draft.harvestDate)} />
        <Row k={t.readyFrom} v={or(draft.readyFrom)} />
        <Row k={t.packaging} v={draft.packaging ? t.packs[draft.packaging] : t.notGiven} />
        <Row k={t.expectedPrice} v={or(draft.expectedPrice && `₹${draft.expectedPrice}`, t.perKg)} />
        <Row k={`🔒 ${t.minPrice}`} v={or(draft.minPrice && `₹${draft.minPrice}`, t.perKg)} />
        <Row k={t.location} v={draft.lat ? `${t.gpsFound} (${draft.lat.toFixed(3)}, ${draft.lng?.toFixed(3)})` : farm ? `${me?.farmer?.village}` : t.notGiven} />
        {!!draft.notes && <Row k={t.notes} v={draft.notes} />}
      </Section>
      <Section title={t.photosTitle} to="/sos/photo">
        {draft.photos.length ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {draft.photos.map((p) => <View key={p.uri} style={{ gap: 2 }}><Image source={{ uri: p.uri }} style={{ width: 80, height: 80, borderRadius: 12 }} accessibilityLabel={t.photoKinds[p.kind]} /><Txt variant="small">{t.photoKinds[p.kind]}</Txt></View>)}
          </View>
        ) : <Txt variant="small">{t.noCamera}</Txt>}
        <GradeBar {...draft.grade} />
        <Txt variant="small">{draft.aiGrade ? t.aiSuggestion : t.manualGrade}</Txt>
        <Txt variant="small">⏱ {spoilageHours(draft.ripeness, draft.shade)} {t.hoursLeft}</Txt>
      </Section>
      {!!draft.transcript && <Section title={t.transcript} to="/sos/voice"><Txt variant="small">“{draft.transcript}”</Txt></Section>}
      {!!msg && <View accessibilityRole="alert"><Txt style={{ color: msg === t.queued ? colors.leaf700 : colors.tomato700 }}>{msg}</Txt></View>}
      <Button title={`✓ ${t.confirmSend}`} onPress={submit} busy={busy} />
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
    </Screen>
  )
}
