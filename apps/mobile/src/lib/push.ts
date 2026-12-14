// Registers the Expo push token with the API so plan changes and new loads reach the phone.
import * as Notifications from 'expo-notifications'
import Constants from 'expo-constants'
import { Platform } from 'react-native'
import { api } from './api'

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: true }),
})

export async function registerPush(): Promise<string | null> {
  if (Platform.OS === 'web') return null
  try {
    const { status } = await Notifications.requestPermissionsAsync()
    if (status !== 'granted') return null
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync('rescue', { name: 'Rescue updates', importance: Notifications.AndroidImportance.HIGH })
    }
    const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId
    if (!projectId) return null // needs an EAS project (npx eas-cli init)
    const { data } = await Notifications.getExpoPushTokenAsync({ projectId })
    await api('/api/v1/me', { method: 'PATCH', body: { deviceToken: data } })
    return data
  } catch {
    return null
  }
}
