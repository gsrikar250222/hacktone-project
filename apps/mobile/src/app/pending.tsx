import { router } from 'expo-router'
import { Screen, Txt, Button } from '../components/ui'
import { useAuth } from '../lib/auth'
import { useI18n } from '../lib/i18n'

/** Screen 19: a new buyer waits for the FPO to verify the business. */
export default function Pending() {
  const { t } = useI18n()
  const { logout, user, reloadMe } = useAuth()
  const check = async () => { const m = await reloadMe(); if (m?.buyer?.verified) router.replace('/loads') }
  return (
    <Screen>
      <Txt variant="title">⏳</Txt>
      <Txt variant="h2">{user?.role === 'buyer' ? t.pendingVerification : t.notBuyer}</Txt>
      {user?.role === 'buyer' && <Button variant="secondary" title={t.retry} onPress={check} />}
      {user?.role === 'buyer' && <Button variant="ghost" title={t.surplusNear} onPress={() => router.push('/surplus')} />}
      <Button variant="ghost" title={t.logout} onPress={async () => { await logout(); router.replace('/') }} />
    </Screen>
  )
}
