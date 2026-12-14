import { Screen, Txt, Button } from '../components/ui'
import { useAuth } from '../lib/auth'
import { useI18n } from '../lib/i18n'

/** Buyer onboarding + verification arrive with the buyer app (Phase 5). */
export default function Pending() {
  const { t } = useI18n()
  const { logout, user } = useAuth()
  return (
    <Screen>
      <Txt variant="title">⏳</Txt>
      <Txt variant="h2">{user?.role === 'buyer' ? t.pendingVerification : t.notBuyer}</Txt>
      <Button variant="ghost" title={t.logout} onPress={logout} />
    </Screen>
  )
}
