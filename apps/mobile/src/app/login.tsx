import { router } from 'expo-router'
import { useState } from 'react'
import { View } from 'react-native'
import { Button, Field, Screen, Txt } from '../components/ui'
import { auth, toE164 } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useI18n } from '../lib/i18n'
import { colors } from '../lib/theme'

export default function Login() {
  const { t, lang } = useI18n()
  const { reloadMe } = useAuth()
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [step, setStep] = useState<'phone' | 'code'>('phone')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [devCode, setDevCode] = useState<string | null>(null)

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setErr('')
    try { await fn() } catch (e) { setErr(e instanceof Error ? (e.message === 'offline' ? t.offline : e.message) : String(e)) } finally { setBusy(false) }
  }
  const send = () => run(async () => { const r = await auth.requestOtp(toE164(phone), lang ?? 'te'); setDevCode(r.devCode ?? null); setStep('code') })
  const verify = () => run(async () => { await auth.verifyOtp(toE164(phone), code); await reloadMe(); router.replace('/') })

  return (
    <Screen>
      <Txt variant="title">{t.appName}</Txt>
      {step === 'phone' ? (
        <View style={{ gap: 16 }}>
          <Field label={t.phone} keyboardType="phone-pad" autoComplete="tel" textContentType="telephoneNumber" value={phone} onChangeText={setPhone} placeholder="98765 43210" />
          <Button title={t.sendCode} onPress={send} busy={busy} disabled={phone.replace(/\D/g, '').length < 10} />
        </View>
      ) : (
        <View style={{ gap: 16 }}>
          <Field label={`${t.enterCode} ${toE164(phone)}`} keyboardType="number-pad" autoComplete="sms-otp" textContentType="oneTimeCode"
            maxLength={6} value={code} onChangeText={(v) => setCode(v.replace(/\D/g, ''))} style={{ fontSize: 28, letterSpacing: 12, textAlign: 'center' }} />
          {devCode && <Txt variant="small">Dev code: {devCode}</Txt>}
          <Button title={t.verify} onPress={verify} busy={busy} disabled={code.length !== 6} />
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Button variant="ghost" title={t.changeNumber} onPress={() => { setStep('phone'); setCode('') }} style={{ flex: 1, marginRight: 8 }} />
            <Button variant="ghost" title={t.resend} onPress={send} style={{ flex: 1 }} />
          </View>
        </View>
      )}
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
    </Screen>
  )
}
