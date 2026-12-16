import { Tabs } from 'expo-router'
import { Text } from 'react-native'
import { useI18n } from '../../lib/i18n'
import { colors, fonts } from '../../lib/theme'

const icon = (e: string) => ({ focused }: { focused: boolean }) => <Text style={{ fontSize: 22, opacity: focused ? 1 : 0.5 }}>{e}</Text>

export default function FarmerTabs() {
  const { t, lang } = useI18n()
  return (
    <Tabs screenOptions={{
      headerShown: false, tabBarActiveTintColor: colors.tomato500,
      tabBarLabelStyle: { fontFamily: lang === 'te' ? fonts.telugu : fonts.bodySemi, fontSize: 12 },
      tabBarStyle: { minHeight: 64, paddingTop: 6 },
    }}>
      <Tabs.Screen name="home" options={{ title: t.home, tabBarIcon: icon('🏠') }} />
      <Tabs.Screen name="cases" options={{ title: t.cases, tabBarIcon: icon('📋') }} />
      <Tabs.Screen name="farm" options={{ title: t.farm, tabBarIcon: icon('🌾') }} />
      <Tabs.Screen name="prices" options={{ title: t.prices, tabBarIcon: icon('📈') }} />
      <Tabs.Screen name="profile" options={{ title: t.profile, tabBarIcon: icon('👤') }} />
    </Tabs>
  )
}
