import { router } from 'expo-router'
import { useEffect, useState } from 'react'
import { View } from 'react-native'
import type { Reliability } from '@harvest/shared'
import { Button, Card, Chip, Screen, Txt } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useI18n } from '../../lib/i18n'
import { colors } from '../../lib/theme'

/** Screen 44: business profile & documents. */
export default function Business() {
  const { t, lang, setLang } = useI18n()
  const { me, logout } = useAuth()
  const b = me?.buyer
  const [rel, setRel] = useState<Reliability | null>(null)
  useEffect(() => { api<Reliability>('/api/v1/buyer/reliability').then(setRel).catch(() => setRel(null)) }, [])
  return (
    <Screen>
      <Txt variant="title">{b?.businessName}</Txt>
      <Card>
        <Txt variant="bold" style={{ color: b?.verified ? colors.leaf700 : colors.sun500 }}>{b?.verified ? `✓ ${t.verified}` : `⏳ ${t.notVerified}`}</Txt>
        <Txt>{b && t.types[b.type]} · {b?.city}</Txt>
        <Txt variant="small">{t.crops}: {b?.acceptedCrops.join(', ')} · {t.grades}: {b?.acceptedGrades.join(', ')}</Txt>
        {b?.gstin && <Txt variant="small">GSTIN {b.gstin}</Txt>}
        {b?.fssaiLicence && <Txt variant="small">FSSAI {b.fssaiLicence}</Txt>}
        <Txt variant="small">⭐ {b?.rating?.toFixed(1)}</Txt>
        {b?.documents.map((d) => <Txt key={d.url} variant="small">📄 {d.kind}</Txt>)}
        <Button variant="ghost" title={t.save} onPress={() => router.push('/onboarding/buyer')} />
      </Card>
      {rel && (
        <Card>
          <Txt variant="label">{t.reliability}</Txt>
          <Txt variant="h2">{rel.score == null ? t.newBuyer : `${rel.score}/100 · ${rel.band}`}</Txt>
          {rel.explain.map((e) => <Txt key={e} variant="small">• {e}</Txt>)}
        </Card>
      )}
      <Card>
        <Txt variant="label">{t.language}</Txt>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Chip label="తెలుగు" selected={lang === 'te'} onPress={() => setLang('te')} />
          <Chip label="English" selected={lang === 'en'} onPress={() => setLang('en')} />
        </View>
      </Card>
      <Button variant="danger" title={t.logout} onPress={async () => { await logout(); router.replace('/') }} />
    </Screen>
  )
}
