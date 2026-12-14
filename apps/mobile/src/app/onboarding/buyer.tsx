import * as Location from 'expo-location'
import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Button, Chip, Field, Screen, Txt } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { CROPS } from '../../lib/sos'
import { colors } from '../../lib/theme'

type BType = 'retail' | 'hotel' | 'processor' | 'storage' | 'mandi' | 'exporter'

/** Screen 18: business, type, GSTIN/FSSAI, location, grades, crops. Documents upload arrives with file storage. */
export default function BuyerOnboarding() {
  const { t, lang } = useI18n()
  const { reloadMe, me } = useAuth()
  const b = me?.buyer
  const [f, setF] = useState({ name: me?.user.name ?? '', businessName: b?.businessName ?? '', city: b?.city ?? '', gstin: b?.gstin ?? '', fssai: b?.fssaiLicence ?? '', receiveHours: String(b?.receiveHours ?? 2) })
  const [type, setType] = useState<BType>((b?.type as BType) ?? 'retail')
  const [crops, setCrops] = useState<string[]>(b?.acceptedCrops ?? ['Tomato'])
  const [grades, setGrades] = useState<string[]>(b?.acceptedGrades ?? ['A'])
  const [loc, setLoc] = useState<{ lat: number; lng: number } | null>(b ? { lat: b.location.coordinates[1], lng: b.location.coordinates[0] } : null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const toggle = (xs: string[], x: string) => (xs.includes(x) ? xs.filter((y) => y !== x) : [...xs, x])

  const gps = async () => {
    const { status } = await Location.requestForegroundPermissionsAsync()
    if (status !== 'granted') return setErr(t.locationDenied)
    const p = await Location.getCurrentPositionAsync({})
    setLoc({ lat: p.coords.latitude, lng: p.coords.longitude })
  }
  const save = async () => {
    setBusy(true); setErr('')
    try {
      await api('/api/v1/me/onboarding/buyer', { method: 'POST', body: {
        name: f.name, businessName: f.businessName, type, city: f.city, location: loc, acceptedCrops: crops, acceptedGrades: grades,
        gstin: f.gstin.toUpperCase() || null, fssaiLicence: f.fssai || null, receiveHours: Number(f.receiveHours) || 2,
      } })
      const m = await reloadMe()
      router.replace(m?.buyer?.verified ? '/loads' : '/pending')
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <Screen>
      <Txt variant="title">{t.buyer}</Txt>
      <Field label={t.yourName} value={f.name} onChangeText={(v) => setF({ ...f, name: v })} />
      <Field label={t.businessName} value={f.businessName} onChangeText={(v) => setF({ ...f, businessName: v })} />
      <Txt variant="label">{t.businessType}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {(Object.keys(t.types) as BType[]).map((k) => <Chip key={k} label={t.types[k]} selected={type === k} onPress={() => setType(k)} />)}
      </View>
      <Field label={t.city} value={f.city} onChangeText={(v) => setF({ ...f, city: v })} />
      <Button variant={loc ? 'secondary' : 'ghost'} title={loc ? `✓ ${t.gpsFound}` : `📍 ${t.useGps}`} onPress={gps} />
      <Field label={t.gstin} value={f.gstin} autoCapitalize="characters" maxLength={15} onChangeText={(v) => setF({ ...f, gstin: v })} />
      <Field label={t.fssai} value={f.fssai} keyboardType="number-pad" maxLength={14} onChangeText={(v) => setF({ ...f, fssai: v.replace(/\D/g, '') })} />
      <Txt variant="label">{t.crops}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={crops.includes(c.id)} onPress={() => setCrops(toggle(crops, c.id))} />)}
      </View>
      <Txt variant="label">{t.grades}</Txt>
      <View style={{ flexDirection: 'row', gap: 8 }}>
        {['A', 'B', 'C'].map((g) => <Chip key={g} label={g} selected={grades.includes(g)} onPress={() => setGrades(toggle(grades, g))} />)}
      </View>
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
      <Button title={t.save} onPress={save} busy={busy} disabled={!(f.name && f.businessName && f.city && loc && crops.length && grades.length)} />
    </Screen>
  )
}
