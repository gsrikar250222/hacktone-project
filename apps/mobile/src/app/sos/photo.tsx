import * as ImagePicker from 'expo-image-picker'
import { Image } from 'expo-image'
import { router } from 'expo-router'
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import NetInfo from '@react-native-community/netinfo'
import { Steps } from '../../components/Steps'
import { Button, Card, Chip, GradeBar, Screen, Txt, s } from '../../components/ui'
import { ApiError, api, newActionId, upload } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { sosQueue } from '../../lib/offline'
import { spoilageHours, useSos, type Grade, type SosDraft } from '../../lib/sos'
import { colors } from '../../lib/theme'

/** SOS step 3: photo, grade split and spoilage countdown, then send. */
export default function Photo() {
  const { t } = useI18n()
  const { draft, set, reset } = useSos()
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [checking, setChecking] = useState(false)
  const hours = spoilageHours(draft.ripeness, draft.shade)

  const shoot = async (camera: boolean) => {
    if (camera) {
      const perm = await ImagePicker.requestCameraPermissionsAsync()
      if (!perm.granted) return setMsg(t.cameraDenied)
    }
    const r = await (camera ? ImagePicker.launchCameraAsync : ImagePicker.launchImageLibraryAsync)({ mediaTypes: ['images'], quality: 0.6 })
    if (r.canceled) return
    const a = r.assets[0]
    set({ photoUri: a.uri, photoToken: null, aiGrade: null })
    setChecking(true); setMsg('')
    try {
      const type = a.mimeType && a.mimeType.startsWith('image/') ? a.mimeType : 'image/jpeg'
      const res = await upload<{ token: string; grade: SosDraft['aiGrade'] }>('/api/v1/uploads/photo', a.uri, a.fileName || 'lot.jpg', type, { crop: draft.crop })
      set({ photoToken: res.token, aiGrade: res.grade, ...(res.grade ? { grade: { A: res.grade.A, B: res.grade.B, C: res.grade.C } } : {}) })
    } catch {
      setMsg(t.uploadFailed)
    } finally { setChecking(false) }
  }

  const bump = (g: keyof Grade, d: number) => {
    const next = { ...draft.grade, [g]: Math.max(0, Math.min(100, draft.grade[g] + d)) }
    // keep the total at 100 by taking/giving from C (or B when C is the one changed)
    const other: keyof Grade = g === 'C' ? 'B' : 'C'
    next[other] = Math.max(0, 100 - (next.A + next.B + next.C - next[other]))
    if (next.A + next.B + next.C === 100) set({ grade: next })
  }

  const submit = async () => {
    setBusy(true); setMsg('')
    const body = {
      crop: draft.crop, qtyKg: Number(draft.qtyKg), reason: draft.reason, lat: draft.lat, lng: draft.lng,
      ripeness: draft.ripeness, shade: draft.shade, transcript: draft.transcript || null, grade: draft.grade,
      voiceToken: draft.voiceToken, photoTokens: draft.photoToken ? [draft.photoToken] : [],
      clientDraftId: newActionId(),
    }
    const queue = async () => { await sosQueue.add(body); reset(); setMsg(t.queued); setTimeout(() => router.replace('/home'), 1500) }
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

  return (
    <Screen>
      <Steps step={3} title={t.photo} />
      {draft.photoUri
        ? <Image source={{ uri: draft.photoUri }} style={{ width: '100%', aspectRatio: 4 / 3, borderRadius: 24 }} accessibilityLabel={t.photo} />
        : <View style={{ aspectRatio: 4 / 3, borderRadius: 24, backgroundColor: colors.soil800, alignItems: 'center', justifyContent: 'center' }}><Txt variant="title">📷</Txt></View>}
      <View style={{ flexDirection: 'row', gap: 10 }}>
        <Button title={t.takePhoto} variant="danger" onPress={() => shoot(true)} style={{ flex: 1 }} />
        <Button title={t.pickPhoto} variant="ghost" onPress={() => shoot(false)} style={{ flex: 1 }} />
      </View>

      <Card>
        <Txt variant="h2">{t.gradeResult}</Txt>
        <GradeBar {...draft.grade} />
        <Txt variant="small">{checking ? t.aiChecking
          : draft.aiGrade ? t.aiSuggested.replace('{model}', draft.aiGrade.model).replace('{pct}', String(Math.round(draft.aiGrade.confidence * 100)))
          : draft.photoToken ? t.aiNone : t.manualGrade}</Txt>
        {!!draft.aiGrade?.notes && <Txt variant="small">{draft.aiGrade.notes}</Txt>}
        {(['A', 'B', 'C'] as const).map((g) => (
          <View key={g} style={[s.row, { justifyContent: 'space-between' }]}>
            <Txt>{t[`grade${g}` as 'gradeA']}</Txt>
            <View style={s.row}>
              <Step label="−" onPress={() => bump(g, -5)} />
              <Txt variant="bold" style={{ width: 52, textAlign: 'center' }}>{draft.grade[g]}%</Txt>
              <Step label="+" onPress={() => bump(g, 5)} />
            </View>
          </View>
        ))}
      </Card>

      <Card>
        <Txt variant="label">{t.ripeness}</Txt>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {(Object.keys(t.ripe) as SosDraft['ripeness'][]).map((r) => <Chip key={r} label={t.ripe[r]} selected={draft.ripeness === r} onPress={() => set({ ripeness: r })} />)}
        </View>
        <Chip label={`${draft.shade ? '✓ ' : ''}${t.shade}`} selected={draft.shade} onPress={() => set({ shade: !draft.shade })} />
        <View style={[s.row, { marginTop: 6 }]}>
          <Txt variant="title" style={{ color: hours < 24 ? colors.tomato600 : colors.leaf700 }}>⏱ {hours}</Txt>
          <Txt>{t.hoursLeft}</Txt>
        </View>
      </Card>

      {!!msg && <View accessibilityRole="alert"><Txt style={{ color: msg === t.queued ? colors.leaf700 : colors.tomato700 }}>{msg}</Txt></View>}
      <Button title={`🔍 ${t.findPlan}`} onPress={submit} busy={busy} disabled={checking} />
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
    </Screen>
  )
}

function Step({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label === '+' ? 'increase' : 'decrease'} onPress={onPress}
      style={{ width: 48, height: 48, borderRadius: 14, backgroundColor: colors.stone100, alignItems: 'center', justifyContent: 'center' }}>
      <Txt variant="h2">{label}</Txt>
    </Pressable>
  )
}
