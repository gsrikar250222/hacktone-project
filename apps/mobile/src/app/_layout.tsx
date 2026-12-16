import { useFonts, PlusJakartaSans_700Bold, PlusJakartaSans_800ExtraBold } from '@expo-google-fonts/plus-jakarta-sans'
import { Inter_400Regular, Inter_500Medium, Inter_600SemiBold, Inter_700Bold } from '@expo-google-fonts/inter'
import { NotoSansTelugu_400Regular, NotoSansTelugu_700Bold } from '@expo-google-fonts/noto-sans-telugu'
import { Stack } from 'expo-router'
import * as SplashScreen from 'expo-splash-screen'
import { StatusBar } from 'expo-status-bar'
import { useEffect } from 'react'
import NetInfo from '@react-native-community/netinfo'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { AuthProvider } from '../lib/auth'
import { I18nProvider } from '../lib/i18n'
import { flushFarmQueue } from '../lib/farm'
import { sosQueue } from '../lib/offline'
import { SosProvider } from '../lib/sos'

SplashScreen.preventAutoHideAsync().catch(() => {})

export default function RootLayout() {
  const [loaded] = useFonts({
    PlusJakartaSans_700Bold, PlusJakartaSans_800ExtraBold, Inter_400Regular, Inter_500Medium, Inter_600SemiBold,
    Inter_700Bold, NotoSansTelugu_400Regular, NotoSansTelugu_700Bold,
  })
  useEffect(() => { if (loaded) SplashScreen.hideAsync().catch(() => {}) }, [loaded])
  // Offline-first: whenever the phone gets signal, send queued SOS reports and farm records.
  useEffect(() => NetInfo.addEventListener((st) => { if (st.isConnected) { sosQueue.flush().catch(() => {}); flushFarmQueue().catch(() => {}) } }), [])
  if (!loaded) return null
  return (
    <SafeAreaProvider>
      <I18nProvider>
        <AuthProvider>
          <SosProvider>
            <StatusBar style="dark" />
            <Stack screenOptions={{ headerShown: false, animation: 'slide_from_right' }} />
          </SosProvider>
        </AuthProvider>
      </I18nProvider>
    </SafeAreaProvider>
  )
}
