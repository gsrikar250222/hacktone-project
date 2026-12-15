import * as Location from 'expo-location'
import { router } from 'expo-router'
import { useEffect, useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import { Button, Card, Chip, Field, Screen, Txt } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { CROPS } from '../../lib/sos'
import { colors } from '../../lib/theme'
import { extractFields, speak, useVoiceRecorder } from '../../lib/voice'

export default function FarmerOnboarding() {
  const { t, lang } = useI18n()
  const { reloadMe } = useAuth()
  const [f, setF] = useState({ name: '', village: '', mandal: '', district: '', upiId: '' })
  const [crops, setCrops] = useState<string[]>(['Tomato'])
  const [loc, setLoc] = useState<{ lat: number; lng: number } | null>(null)
  const [fpos, setFpos] = useState<{ id: string; name: string }[]>([])
  const [fpoId, setFpoId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => { api<{ id: string; name: string }[]>('/api/v1/fpos', { auth: false }).then(setFpos).catch(() => {}) }, [])

  // Speak instead of typing: fills only empty fields, never the phone number (already verified by OTP).
  const [heard, setHeard] = useState<Record<string, true>>({})
  const [voiceMsg, setVoiceMsg] = useState('')
  const rec = useVoiceRecorder(lang, async (text) => {
    if (!text) return setVoiceMsg(t.nothingHeard)
    try {
      const r = await extractFields('registration', text, lang)
      const got: Record<string, true> = {}
      setF((x) => {
        const n = { ...x }
        for (const k of ['name', 'village', 'mandal', 'district'] as const) {
          const v = r.fields[k]?.value
          if (v && !x[k]) { n[k] = String(v); got[k] = true }
        }
        return n
      })
      if (r.fields.fpoId && fpoId === null) { setFpoId(String(r.fields.fpoId.value)); got.fpoId = true }
      setHeard((h) => ({ ...h, ...got }))
      const ask = r.prompts.map((p) => (lang === 'en' ? p.en : p.te)).join(' ')
      const head = Object.keys(r.fields).length ? t.filled.replace('{n}', String(Object.keys(r.fields).length)) : t.nothingHeard
      setVoiceMsg(`${head} ${ask}`.trim()); speak(`${head} ${ask}`.trim(), lang)
    } catch { setVoiceMsg(t.nothingHeard) }
  })
  const tag = (k: string) => (heard[k] ? ` · 🎙️ ${t.fromVoice}` : '')

  const gps = async () => {
    setErr('')
    const { status } = await Location.requestForegroundPermissionsAsync()
    if (status !== 'granted') return setErr(t.locationDenied)
    const p = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced })
    setLoc({ lat: p.coords.latitude, lng: p.coords.longitude })
    try {
      const [g] = await Location.reverseGeocodeAsync(p.coords)
      if (g) setF((x) => ({ ...x, village: x.village || g.city || g.subregion || '', district: x.district || g.subregion || g.region || '' }))
    } catch { /* reverse geocoding is optional */ }
  }

  const save = async () => {
    setBusy(true); setErr('')
    try {
      await api('/api/v1/me/onboarding/farmer', { method: 'POST', body: {
        name: f.name, village: f.village, mandal: f.mandal || null, district: f.district, location: loc, crops, fpoId, upiId: f.upiId || null,
      } })
      await reloadMe()
      router.replace('/home')
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  const ok = f.name && f.village && f.district && loc
  return (
    <Screen>
      <Txt variant="title">{t.farmer}</Txt>
      <Card>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14 }}>
          <Pressable accessibilityRole="button" accessibilityLabel={rec.recording ? t.stop : t.speakToFill} onPress={rec.toggle}
            style={{ width: 84, height: 84, borderRadius: 42, alignItems: 'center', justifyContent: 'center', backgroundColor: rec.recording ? colors.tomato500 : colors.soil900 }}>
            <Text style={{ fontSize: 36 }}>{rec.recording ? '⏹' : '🎙️'}</Text>
          </Pressable>
          <View style={{ flex: 1 }}>
            <Txt variant="bold">{rec.recording ? `${t.listening} ${rec.seconds}s` : rec.busy ? t.transcribing : t.speakToFill}</Txt>
            <Txt variant="small">{t.speakToFillHint}</Txt>
          </View>
        </View>
        {!!voiceMsg && <View accessibilityLiveRegion="polite"><Txt variant="small" style={{ color: colors.leaf700 }}>{voiceMsg}</Txt></View>}
        {rec.error === 'mic' && <Txt variant="small" style={{ color: colors.tomato700 }}>{t.micDenied}</Txt>}
        {rec.error === 'upload' && <Txt variant="small" style={{ color: colors.tomato700 }}>{t.uploadFailed}</Txt>}
      </Card>
      <Field label={`${t.yourName}${tag('name')}`} value={f.name} onChangeText={(v) => setF({ ...f, name: v })} autoComplete="name" />
      <Button variant={loc ? 'secondary' : 'ghost'} title={loc ? `✓ ${t.gpsFound}` : `📍 ${t.useGps}`} onPress={gps} />
      <Field label={`${t.village}${tag('village')}`} value={f.village} onChangeText={(v) => setF({ ...f, village: v })} />
      <Field label={`${t.mandal}${tag('mandal')}`} value={f.mandal} onChangeText={(v) => setF({ ...f, mandal: v })} />
      <Field label={`${t.district}${tag('district')}`} value={f.district} onChangeText={(v) => setF({ ...f, district: v })} />
      <Txt variant="label">{t.crops}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={crops.includes(c.id)}
          onPress={() => setCrops((xs) => (xs.includes(c.id) ? xs.filter((x) => x !== c.id) : [...xs, c.id]))} />)}
      </View>
      <Txt variant="label">{t.fpo}{tag('fpoId')}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Chip label={t.noFpo} selected={fpoId === null} onPress={() => setFpoId(null)} />
        {fpos.map((x) => <Chip key={x.id} label={x.name} selected={fpoId === x.id} onPress={() => setFpoId(x.id)} />)}
      </View>
      <Field label={t.upi} value={f.upiId} onChangeText={(v) => setF({ ...f, upiId: v.trim() })} autoCapitalize="none" placeholder="name@bank" />
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
      <Button title={t.save} onPress={save} busy={busy} disabled={!ok} />
    </Screen>
  )
}
