import { router } from 'expo-router'
import { useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import { Steps } from '../../components/Steps'
import { Button, Field, Screen, Txt } from '../../components/ui'
import { useI18n } from '../../lib/i18n'
import { applyVoice, useSos } from '../../lib/sos'
import { colors } from '../../lib/theme'
import { extractFields, speak, useVoiceRecorder } from '../../lib/voice'

/** Listing step 1: the farmer says what happened. DARE writes it down, fills the details it heard (never guesses),
 *  and reads out what is still missing. The transcript stays editable and typing always works. */
export default function Voice() {
  const { t, lang } = useI18n()
  const { draft, set } = useSos()
  const [msg, setMsg] = useState('')
  const [filling, setFilling] = useState(false)

  const fill = async (text: string) => {
    if (!text.trim()) return
    setFilling(true); setMsg('')
    try {
      const r = await extractFields('listing', text, lang)
      set((d) => applyVoice(d, r.fields))
      const ask = r.prompts.map((p) => (lang === 'en' ? p.en : p.te)).join(' ')
      const n = Object.keys(r.fields).length
      const head = n ? t.filled.replace('{n}', String(n)) : t.nothingHeard
      setMsg(ask ? `${head} ${ask}` : head)
      speak(ask ? `${head} ${ask}` : head, lang)
    } catch { setMsg(t.nothingHeard) } finally { setFilling(false) }
  }

  const rec = useVoiceRecorder(lang, (text, token, uri) => {
    const full = text ? (draft.transcript ? `${draft.transcript}\n${text}` : text) : draft.transcript
    set({ voiceToken: token, voiceUri: uri, transcript: full })
    if (text) void fill(full)
  })
  const errText = rec.error === 'mic' ? t.micDenied : rec.error === 'upload' ? t.uploadFailed : rec.error === 'empty' ? t.noTranscript : rec.error

  return (
    <Screen>
      <Steps step={1} title={t.speak} />
      <Txt variant="small">{t.speakListingHint}</Txt>
      <View style={{ alignItems: 'center', gap: 12, paddingVertical: 12 }}>
        <Pressable accessibilityRole="button" accessibilityLabel={rec.recording ? t.stop : t.record} onPress={rec.toggle}
          style={{ width: 150, height: 150, borderRadius: 75, alignItems: 'center', justifyContent: 'center',
            backgroundColor: rec.recording ? colors.tomato500 : colors.soil900 }}>
          <Text style={{ fontSize: 56 }}>{rec.recording ? '⏹' : '🎙️'}</Text>
        </Pressable>
        <Txt variant="bold">{rec.recording ? `${t.listening} ${rec.seconds}s` : draft.voiceUri ? '✓' : t.record}</Txt>
      </View>
      <Field label={t.transcript} multiline value={draft.transcript} onChangeText={(v) => set({ transcript: v })} />
      <Txt variant="small">{rec.busy ? t.transcribing : filling ? '…' : t.transcriptHint}</Txt>
      {!!draft.transcript.trim() && <Button variant="ghost" title={`✨ ${t.fillFromVoice}`} busy={filling} onPress={() => fill(draft.transcript)} />}
      {!!msg && <View accessibilityLiveRegion="polite"><Txt style={{ color: colors.leaf700 }}>{msg}</Txt></View>}
      {!!errText && <Txt style={{ color: colors.tomato700 }}>{errText}</Txt>}
      <Button title={t.next} onPress={() => router.push('/sos/details')} disabled={rec.recording || rec.busy} />
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
    </Screen>
  )
}
