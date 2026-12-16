import * as ImagePicker from 'expo-image-picker'
import { Image } from 'expo-image'
import { router } from 'expo-router'
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { Steps } from '../../components/Steps'
import { Button, Card, Chip, GradeBar, Screen, Txt, s } from '../../components/ui'
import { upload } from '../../lib/api'
import { useI18n } from '../../lib/i18n'
import { spoilageHours, useSos, type DraftPhoto, type Grade, type PhotoKind, type SosDraft } from '../../lib/sos'
import { colors } from '../../lib/theme'

const KINDS: PhotoKind[] = ['full_lot', 'close_up', 'damage', 'packaging', 'scale']
const MAX = 6

/** Listing step 3: guided photos (whole lot required, others optional), grade split and spoilage countdown.
 *  Each photo uploads on its own and can be retried, retaken or removed. */
export default function Photo() {
  const { t } = useI18n()
  const { draft, set } = useSos()
  const [msg, setMsg] = useState('')
  const hours = spoilageHours(draft.ripeness, draft.shade)
  const sending = draft.photos.some((p) => p.status === 'sending')

  const patch = (uri: string, p: Partial<DraftPhoto>) => set((d) => ({ photos: d.photos.map((x) => (x.uri === uri ? { ...x, ...p } : x)) }))

  const send = async (ph: DraftPhoto, type: string, name: string) => {
    patch(ph.uri, { status: 'sending' })
    try {
      const res = await upload<{ token: string; grade: SosDraft['aiGrade'] }>('/api/v1/uploads/photo', ph.uri, name, type, { crop: draft.crop, kind: ph.kind })
      patch(ph.uri, { status: 'sent', token: res.token, grade: res.grade })
      if (res.grade) set({ aiGrade: res.grade, grade: { A: res.grade.A, B: res.grade.B, C: res.grade.C } })
    } catch { patch(ph.uri, { status: 'failed' }) }
  }

  const shoot = async (kind: PhotoKind, camera: boolean, replace?: string) => {
    setMsg('')
    if (camera) {
      const perm = await ImagePicker.requestCameraPermissionsAsync()
      if (!perm.granted) return setMsg(t.cameraDenied)
    }
    const r = await (camera ? ImagePicker.launchCameraAsync : ImagePicker.launchImageLibraryAsync)({ mediaTypes: ['images'], quality: 0.6 })
    if (r.canceled) return
    const a = r.assets[0]
    const type = a.mimeType && a.mimeType.startsWith('image/') ? a.mimeType : 'image/jpeg'
    const ph: DraftPhoto = { uri: a.uri, kind, token: null, status: 'sending' }
    set((d) => ({ photos: [...d.photos.filter((x) => x.uri !== replace), ph], noCamera: false }))
    void send(ph, type, a.fileName || `${kind}.jpg`)
  }

  const bump = (g: keyof Grade, dlt: number) => {
    const next = { ...draft.grade, [g]: Math.max(0, Math.min(100, draft.grade[g] + dlt)) }
    const other: keyof Grade = g === 'C' ? 'B' : 'C'
    next[other] = Math.max(0, 100 - (next.A + next.B + next.C - next[other]))
    if (next.A + next.B + next.C === 100) set({ grade: next })
  }

  const hasLot = draft.photos.some((p) => p.kind === 'full_lot' && p.status === 'sent')
  const canGo = !sending && (hasLot || draft.noCamera)
  return (
    <Screen>
      <Steps step={3} title={t.photosTitle} />
      {KINDS.map((k) => {
        const shots = draft.photos.filter((p) => p.kind === k)
        return (
          <Card key={k}>
            <View style={[s.row, { justifyContent: 'space-between' }]}>
              <Txt variant="bold">{t.photoKinds[k]}</Txt>
              <Txt variant="small" style={{ color: k === 'full_lot' ? colors.tomato600 : colors.stone500 }}>{k === 'full_lot' ? t.required : t.optional}</Txt>
            </View>
            {shots.map((p) => (
              <View key={p.uri} style={[s.row, { gap: 10 }]}>
                <Image source={{ uri: p.uri }} style={{ width: 72, height: 72, borderRadius: 12 }} accessibilityLabel={t.photoKinds[k]} />
                <View style={{ flex: 1, gap: 4 }}>
                  <Pressable accessibilityRole="button" disabled={p.status !== 'failed'} onPress={() => send(p, 'image/jpeg', `${k}.jpg`)}>
                    <Txt variant="small" style={{ color: p.status === 'failed' ? colors.tomato700 : colors.stone500 }}>
                      {p.status === 'sending' ? t.sending : p.status === 'sent' ? `✓ ${t.sent}` : t.failed}
                    </Txt>
                  </Pressable>
                  <View style={{ flexDirection: 'row', gap: 8 }}>
                    <Chip label={t.retake} onPress={() => shoot(k, true, p.uri)} />
                    <Chip label={t.remove} onPress={() => set((d) => ({ photos: d.photos.filter((x) => x.uri !== p.uri) }))} />
                  </View>
                </View>
              </View>
            ))}
            {draft.photos.length < MAX && (shots.length === 0 || k === 'damage') && (
              <View style={{ flexDirection: 'row', gap: 10 }}>
                <Button title={`📷 ${t.takePhoto}`} variant={k === 'full_lot' ? 'danger' : 'ghost'} onPress={() => shoot(k, true)} style={{ flex: 1 }} />
                <Button title={t.pickPhoto} variant="ghost" onPress={() => shoot(k, false)} style={{ flex: 1 }} />
              </View>
            )}
          </Card>
        )
      })}
      {!hasLot && <Chip label={`${draft.noCamera ? '✓ ' : ''}${t.noCamera}`} selected={draft.noCamera} onPress={() => set({ noCamera: !draft.noCamera })} />}

      <Card>
        <Txt variant="h2">{t.gradeResult}</Txt>
        <GradeBar {...draft.grade} />
        <Txt variant="small">{draft.aiGrade ? `${t.aiSuggested.replace('{model}', draft.aiGrade.model).replace('{pct}', String(Math.round(draft.aiGrade.confidence * 100)))} · ${t.aiSuggestion}` : t.manualGrade}</Txt>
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

      {!!msg && <View accessibilityRole="alert"><Txt style={{ color: colors.tomato700 }}>{msg}</Txt></View>}
      {!canGo && !sending && <Txt variant="small" style={{ color: colors.tomato700 }}>{t.needFullLot}</Txt>}
      <Button title={t.next} onPress={() => router.push('/sos/review')} disabled={!canGo} />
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
