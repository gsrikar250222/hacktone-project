// Voice helpers shared by registration and the listing flow: record → transcribe (server) → extract fields
// (server, never invents) → speak what is still missing. Every step has a typed fallback.
import { RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, useAudioRecorderState } from 'expo-audio'
import * as Speech from 'expo-speech'
import { useState } from 'react'
import { api, upload } from './api'

export type Extracted = {
  provider: string
  transcript: string
  fields: Record<string, { value: string | number; evidence: string }>
  missing: string[]
  prompts: { field: string; te: string; en: string }[]
}

/** Read text aloud in the farmer's language. Silent if the phone has no voice for it; the text is always on screen. */
export function speak(text: string, lang: string | null | undefined) {
  try {
    Speech.stop()
    Speech.speak(text, { language: lang === 'en' ? 'en-IN' : 'te-IN', rate: 0.9 })
  } catch { /* no TTS engine: text stays visible */ }
}

export async function extractFields(form: 'registration' | 'listing', transcript: string, lang: string | null | undefined) {
  return api<Extracted>('/api/v1/extract', { method: 'POST', body: { form, transcript, language: lang === 'en' ? 'en' : 'te' } })
}

/** One big mic button: tap to record, tap to stop; the recording is uploaded and transcribed on the server. */
export function useVoiceRecorder(lang: string | null | undefined, onText: (text: string, token: string, uri: string) => void) {
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY)
  const state = useAudioRecorderState(recorder)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<'' | 'mic' | 'upload' | 'empty' | string>('')

  const send = async (uri: string) => {
    setBusy(true)
    try {
      const ext = uri.split('.').pop()?.toLowerCase()
      const type = ext === 'webm' ? 'audio/webm' : ext === 'wav' ? 'audio/wav' : 'audio/m4a'
      const r = await upload<{ token: string; transcript: string | null }>('/api/v1/uploads/voice', uri, `voice.${ext || 'm4a'}`, type, { language: lang ?? 'te' })
      if (r.transcript) onText(r.transcript, r.token, uri)
      else { setError('empty'); onText('', r.token, uri) }
    } catch { setError('upload') } finally { setBusy(false) }
  }

  const toggle = async () => {
    setError('')
    try {
      if (state.isRecording) {
        await recorder.stop()
        if (recorder.uri) void send(recorder.uri)
        return
      }
      const perm = await requestRecordingPermissionsAsync()
      if (!perm.granted) return setError('mic')
      Speech.stop()
      await setAudioModeAsync({ playsInSilentMode: true, allowsRecording: true })
      await recorder.prepareToRecordAsync()
      recorder.record()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }
  return { toggle, recording: state.isRecording, seconds: Math.round((state.durationMillis ?? 0) / 1000), busy, error }
}

export const isoDay = (offset: number) => {
  const d = new Date(Date.now() + 5.5 * 3600_000 + offset * 86400_000) // India date
  return d.toISOString().slice(0, 10)
}
