import * as Location from 'expo-location'
import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Steps } from '../../components/Steps'
import { Button, Card, Chip, Field, Screen, Txt } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { CROPS, useSos, type SosDraft } from '../../lib/sos'
import { colors } from '../../lib/theme'
import { isoDay } from '../../lib/voice'

/** Listing step 2: crop, quantity, what happened, dates, packing, prices and location. Values heard in step 1 are
 *  already filled and marked "from your voice"; required ones still missing are marked. */
export default function Details() {
  const { t, lang } = useI18n()
  const { me } = useAuth()
  const { draft, set } = useSos()
  const [locMsg, setLocMsg] = useState('')
  const reasons = Object.entries(t.reasons) as [SosDraft['reason'], string][]
  const farm = me?.farmer?.location.coordinates
  const heard = (k: string) => (draft.voiceFields[k] ? ` · 🎙️ ${t.fromVoice}` : '')
  const num = (v: string) => v.replace(/[^\d.]/g, '')

  const gps = async () => {
    const { status } = await Location.requestForegroundPermissionsAsync()
    if (status !== 'granted') return setLocMsg(t.locationDenied)
    const p = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced })
    set({ lat: p.coords.latitude, lng: p.coords.longitude })
    setLocMsg(t.gpsFound)
  }
  const qty = Number(draft.qtyKg)
  const days: [string, number][] = [[t.yesterday, -1], [t.today, 0], [t.tomorrow, 1]]
  return (
    <Screen>
      <Steps step={2} title={t.crop} />
      <Txt variant="label">{t.crop}{heard('crop')}</Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {CROPS.map((c) => <Chip key={c.id} label={`${c.emoji} ${lang === 'te' ? c.te : c.id}`} selected={draft.crop === c.id} onPress={() => set({ crop: c.id })} />)}
      </View>
      <Field label={`${t.variety}${heard('variety')}`} value={draft.variety} onChangeText={(v) => set({ variety: v })} maxLength={60} />
      <Field label={`${t.qty}${heard('qtyKg')}${qty > 0 ? '' : ` · ${t.missingInfo}`}`} keyboardType="number-pad" value={draft.qtyKg}
        onChangeText={(v) => set({ qtyKg: v.replace(/[^\d]/g, '') })} placeholder="1000" />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        {[500, 1000, 2000].map((n) => <Chip key={n} label={`${n} ${t.kg}`} selected={qty === n} onPress={() => set({ qtyKg: String(n) })} />)}
      </View>

      <Txt variant="label">{t.reason}{heard('reason')}</Txt>
      <View style={{ gap: 8 }}>
        {reasons.map(([k, label]) => <Chip key={k} label={label} selected={draft.reason === k} onPress={() => set({ reason: k })} />)}
      </View>

      <Card>
        <Txt variant="label">{t.harvestDate}{heard('harvestDate')}</Txt>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {days.slice(0, 2).map(([l, o]) => <Chip key={o} label={l} selected={draft.harvestDate === isoDay(o)} onPress={() => set({ harvestDate: isoDay(o) })} />)}
          {draft.harvestDate && ![isoDay(-1), isoDay(0)].includes(draft.harvestDate) && <Chip label={draft.harvestDate} selected onPress={() => set({ harvestDate: null })} />}
        </View>
        <Txt variant="label">{t.readyFrom}{heard('readyFrom')}</Txt>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {days.slice(1).map(([l, o]) => <Chip key={o} label={l} selected={draft.readyFrom === isoDay(o)} onPress={() => set({ readyFrom: isoDay(o) })} />)}
          {draft.readyFrom && ![isoDay(0), isoDay(1)].includes(draft.readyFrom) && <Chip label={draft.readyFrom} selected onPress={() => set({ readyFrom: null })} />}
        </View>
        <Txt variant="label">{t.packaging}{heard('packaging')}</Txt>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {(Object.keys(t.packs) as NonNullable<SosDraft['packaging']>[]).map((k) => <Chip key={k} label={t.packs[k]} selected={draft.packaging === k} onPress={() => set({ packaging: draft.packaging === k ? null : k })} />)}
        </View>
      </Card>

      <Card>
        <Field label={`${t.expectedPrice}${heard('expectedPricePerKg')}`} keyboardType="decimal-pad" value={draft.expectedPrice} onChangeText={(v) => set({ expectedPrice: num(v) })} />
        <Field label={`🔒 ${t.minPrice}${heard('minPricePerKg')}`} keyboardType="decimal-pad" value={draft.minPrice} onChangeText={(v) => set({ minPrice: num(v) })} />
        <Txt variant="small">{t.minPricePrivate}</Txt>
      </Card>

      <Txt variant="label">{t.location}</Txt>
      <Button variant={draft.lat ? 'secondary' : 'ghost'} title={draft.lat ? `✓ ${t.gpsFound}` : `📍 ${t.useGps}`} onPress={gps} />
      <Txt variant="small">{locMsg || (farm ? `${me?.farmer?.village} (${farm[1].toFixed(2)}, ${farm[0].toFixed(2)})` : '')}</Txt>
      <Field label={t.notes} multiline value={draft.notes} onChangeText={(v) => set({ notes: v.slice(0, 500) })} />

      <Button title={t.next} onPress={() => router.push('/sos/photo')} disabled={!(qty > 0)} />
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
      {!(qty > 0) && <Txt variant="small" style={{ color: colors.stone500 }}>{t.missingInfo}: {t.qty}</Txt>}
    </Screen>
  )
}
