import { Redirect } from 'expo-router'
import { useAuth } from '../lib/auth'
import { useI18n } from '../lib/i18n'
import { Loading } from '../components/ui'

/** Routes the user to the right place: language → login → role → onboarding → app. */
export default function Gate() {
  const { lang, ready: langReady } = useI18n()
  const { user, me, ready } = useAuth()
  if (!langReady || !ready) return <Loading />
  if (!lang) return <Redirect href="/language" />
  if (!user) return <Redirect href="/login" />
  if (!user.role) return <Redirect href="/role" />
  if (user.role === 'farmer') return me?.onboardingComplete ? <Redirect href="/home" /> : <Redirect href="/onboarding/farmer" />
  if (user.role === 'buyer') return !me?.buyer ? <Redirect href="/onboarding/buyer" /> : me.buyer.verified ? <Redirect href="/loads" /> : <Redirect href="/pending" />
  return <Redirect href="/pending" />
}
