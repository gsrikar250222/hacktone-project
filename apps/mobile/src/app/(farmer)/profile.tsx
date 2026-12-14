import { router } from 'expo-router'
import { View } from 'react-native'
import { Button, Card, Chip, Screen, Txt } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'

export default function Profile() {
  const { t, lang, setLang } = useI18n()
  const { me, logout, reloadMe } = useAuth()
  const f = me?.farmer
  const switchLang = async (l: 'en' | 'te') => { setLang(l); try { await api('/api/v1/me', { method: 'PATCH', body: { language: l } }); await reloadMe() } catch { /* offline: local only */ } }
  return (
    <Screen>
      <Txt variant="title">{t.profile}</Txt>
      <Card>
        <Txt variant="h2">{me?.user.name}</Txt>
        <Txt variant="small">{me?.user.phone}</Txt>
        {f && <Txt>{f.village}, {f.district}</Txt>}
        {f?.crops?.length ? <Txt variant="small">{f.crops.join(', ')}</Txt> : null}
      </Card>
      <Card>
        <Txt variant="label">{t.upi}</Txt>
        <Txt variant="bold">{f?.upiId ?? '—'}</Txt>
        <Txt variant="small">{f?.bankVerified ? '✓ verified' : 'not verified yet'}</Txt>
        <Button variant="ghost" title={t.save} onPress={() => router.push('/onboarding/farmer')} />
      </Card>
      <Card>
        <Txt variant="label">{t.language}</Txt>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Chip label="తెలుగు" selected={lang === 'te'} onPress={() => switchLang('te')} />
          <Chip label="English" selected={lang === 'en'} onPress={() => switchLang('en')} />
        </View>
      </Card>
      <Button variant="ghost" title={`❓ ${t.help}`} onPress={() => router.push('/help')} />
      <Button variant="danger" title={t.logout} onPress={async () => { await logout(); router.replace('/') }} />
    </Screen>
  )
}
