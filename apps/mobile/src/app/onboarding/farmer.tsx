import * as Location from 'expo-location'
import { router } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import { Button, Chip, Field, Screen, Txt } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { CROPS } from '../../lib/sos'
import { colors } from '../../lib/theme'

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
      <Field label={t.yourName} value={f.name} onChangeText={(v) => setF({ ...f, name: v })} autoComplete="name" />
      <Button variant={loc ? 'secondary' : 'ghost'} title={loc ? `✓ ${t.gpsFound}` : `📍 ${t.useGps}`} onPress={gps} />
      <Field label={t.village} value={f.village} onChangeText={(v) => setF({ ...f, village: v })} />
      <Field label={t.mandal} value={f.mandal} onChangeText={(v) => setF({ ...f, mandal: v })} />
      <Field label={t.district} value={f.district} onChangeText={(v) => setF({ ...f, district: v })} />
      <Txt variant="label">{t.crops}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={crops.includes(c.id)}
          onPress={() => setCrops((xs) => (xs.includes(c.id) ? xs.filter((x) => x !== c.id) : [...xs, c.id]))} />)}
      </View>
      <Txt variant="label">{t.fpo}</Txt>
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
