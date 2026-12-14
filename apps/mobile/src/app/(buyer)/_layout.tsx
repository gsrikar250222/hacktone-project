import { Tabs } from 'expo-router'
import { Text } from 'react-native'
import { useI18n } from '../../lib/i18n'
import { colors, fonts } from '../../lib/theme'

const icon = (e: string) => ({ focused }: { focused: boolean }) => <Text style={{ fontSize: 22, opacity: focused ? 1 : 0.5 }}>{e}</Text>

export default function BuyerTabs() {
  const { t, lang } = useI18n()
  return (
    <Tabs screenOptions={{ headerShown: false, tabBarActiveTintColor: colors.violet600,
      tabBarLabelStyle: { fontFamily: lang === 'te' ? fonts.telugu : fonts.bodySemi, fontSize: 12 }, tabBarStyle: { minHeight: 64, paddingTop: 6 } }}>
      <Tabs.Screen name="loads" options={{ title: t.loads, tabBarIcon: icon('🚚') }} />
      <Tabs.Screen name="surplus" options={{ title: t.surplus, tabBarIcon: icon('🍅') }} />
      <Tabs.Screen name="offers" options={{ title: t.offers, tabBarIcon: icon('📦') }} />
      <Tabs.Screen name="payments" options={{ title: t.payments, tabBarIcon: icon('₹') }} />
      <Tabs.Screen name="business" options={{ title: t.business, tabBarIcon: icon('🏪') }} />
    </Tabs>
  )
}
