import { RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, useAudioRecorderState } from 'expo-audio'
import { router } from 'expo-router'
import { useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import { Steps } from '../../components/Steps'
import { Button, Field, Screen, Txt } from '../../components/ui'
import { useI18n } from '../../lib/i18n'
import { useSos } from '../../lib/sos'
import { colors } from '../../lib/theme'

/** SOS step 1: the farmer explains the problem by voice. The transcript stays editable. */
export default function Voice() {
  const { t } = useI18n()
  const { draft, set } = useSos()
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY)
  const state = useAudioRecorderState(recorder)
  const [err, setErr] = useState('')

  const toggle = async () => {
    setErr('')
    try {
      if (state.isRecording) {
        await recorder.stop()
        set({ voiceUri: recorder.uri })
        return
      }
      const perm = await requestRecordingPermissionsAsync()
      if (!perm.granted) return setErr(t.micDenied)
      await setAudioModeAsync({ playsInSilentMode: true, allowsRecording: true })
      await recorder.prepareToRecordAsync()
      recorder.record()
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }

  return (
    <Screen>
      <Steps step={1} title={t.speak} />
      <View style={{ alignItems: 'center', gap: 12, paddingVertical: 12 }}>
        <Pressable accessibilityRole="button" accessibilityLabel={state.isRecording ? t.stop : t.record} onPress={toggle}
          style={{ width: 150, height: 150, borderRadius: 75, alignItems: 'center', justifyContent: 'center',
            backgroundColor: state.isRecording ? colors.tomato500 : colors.soil900 }}>
          <Text style={{ fontSize: 56 }}>{state.isRecording ? '⏹' : '🎙️'}</Text>
        </Pressable>
        <Txt variant="bold">{state.isRecording ? `${t.listening} ${Math.round((state.durationMillis ?? 0) / 1000)}s` : draft.voiceUri ? '✓' : t.record}</Txt>
      </View>
      <Field label={t.transcript} multiline value={draft.transcript} onChangeText={(v) => set({ transcript: v })} />
      <Txt variant="small">{t.transcriptHint}</Txt>
      {!!err && <Txt style={{ color: colors.tomato700 }}>{err}</Txt>}
      <Button title={t.next} onPress={() => router.push('/sos/details')} disabled={state.isRecording} />
      <Button variant="ghost" title={t.back} onPress={() => router.back()} />
    </Screen>
  )
}
