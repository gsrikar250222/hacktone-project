import * as Location from 'expo-location'
import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Steps } from '../../components/Steps'
import { Button, Chip, Field, Screen, Txt } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { CROPS, useSos, type SosDraft } from '../../lib/sos'
import { colors } from '../../lib/theme'

/** SOS step 2: crop, quantity, location and what went wrong. */
export default function Details() {
  const { t, lang } = useI18n()
  const { me } = useAuth()
  const { draft, set } = useSos()
  const [locMsg, setLocMsg] = useState('')
  const reasons = Object.entries(t.reasons) as [SosDraft['reason'], string][]
  const farm = me?.farmer?.location.coordinates

  const gps = async () => {
    const { status } = await Location.requestForegroundPermissionsAsync()
    if (status !== 'granted') return setLocMsg(t.locationDenied)
    const p = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced })
    set({ lat: p.coords.latitude, lng: p.coords.longitude })
    setLocMsg(t.gpsFound)
  }
  const qty = Number(draft.qtyKg)
  return (
    <Screen>
      <Steps step={2} title={t.crop} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={draft.crop === c.id} onPress={() => set({ crop: c.id })} />)}
      </View>
      <Field label={t.qty} keyboardType="number-pad" value={draft.qtyKg} onChangeText={(v) => set({ qtyKg: v.replace(/[^\d]/g, '') })} placeholder="1000" />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        {[500, 1000, 2000].map((n) => <Chip key={n} label={`${n} ${t.kg}`} selected={qty === n} onPress={() => set({ qtyKg: String(n) })} />)}
      </View>
      <Txt variant="label">{t.location}</Txt>
      <Button variant={draft.lat ? 'secondary' : 'ghost'} title={draft.lat ? `✓ ${t.gpsFound}` : `📍 ${t.useGps}`} onPress={gps} />
      <Txt variant="small">{locMsg || (farm ? `${me?.farmer?.village} (${farm[1].toFixed(2)}, ${farm[0].toFixed(2)})` : '')}</Txt>
      <Txt variant="label">{t.reason}</Txt>
      <View style={{ gap: 8 }}>
        {reasons.map(([k, label]) => <Chip key={k} label={label} selected={draft.reason === k} onPress={() => set({ reason: k })} />)}
      </View>
      <Button title={t.next} onPress={() => router.push('/sos/photo')} disabled={!(qty > 0)} />
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
      {!(qty > 0) && <Txt variant="small" style={{ color: colors.stone500 }}>{t.qty}</Txt>}
    </Screen>
  )
}
