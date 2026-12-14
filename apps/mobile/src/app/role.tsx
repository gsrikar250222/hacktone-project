import { router } from 'expo-router'
import { Pressable, Text, View } from 'react-native'
import { Screen, Txt } from '../components/ui'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'

export default function RoleSelect() {
  const { t } = useI18n()
  const roles = [
    { emoji: '👨‍🌾', title: t.farmer, sub: t.farmerSub, to: '/onboarding/farmer' as const, bg: colors.leaf600 },
    { emoji: '🏪', title: t.buyer, sub: t.buyerSub, to: '/onboarding/buyer' as const, bg: colors.violet600 },
  ]
  return (
    <Screen>
      <Txt variant="title">{t.whoAreYou}</Txt>
      {roles.map((r) => (
        <Pressable key={r.title} accessibilityRole="button" accessibilityLabel={`${r.title}. ${r.sub}`} onPress={() => router.push(r.to)}
          style={{ flexDirection: 'row', gap: 16, alignItems: 'center', padding: 20, borderRadius: 24, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.stone200 }}>
          <View style={{ width: 64, height: 64, borderRadius: 20, backgroundColor: r.bg, alignItems: 'center', justifyContent: 'center' }}><Text style={{ fontSize: 32 }}>{r.emoji}</Text></View>
          <View style={{ flex: 1 }}><Txt variant="h2">{r.title}</Txt><Txt variant="small">{r.sub}</Txt></View>
        </Pressable>
      ))}
    </Screen>
  )
}
