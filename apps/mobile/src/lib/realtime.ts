// WebSocket client: authenticates with the in-memory access token and reconnects with backoff.
import { useEffect, useRef } from 'react'
import { API_URL, auth, refresh } from './api'

export type RtEvent = { event: string; data: Record<string, unknown>; at?: string }

export function useRealtime(onEvent: (e: RtEvent) => void, watchCaseId?: string) {
  const cb = useRef(onEvent)
  cb.current = onEvent
  useEffect(() => {
    let ws: WebSocket | null = null, stopped = false, attempt = 0, timer: ReturnType<typeof setTimeout> | undefined
    const schedule = () => { if (!stopped) timer = setTimeout(open, Math.min(30000, 1000 * 2 ** attempt++)) }
    const open = async () => {
      if (stopped) return
      if (!auth.token()) { try { await refresh() } catch { return schedule() } }
      ws = new WebSocket(API_URL.replace(/^http/, 'ws') + '/ws')
      ws.onopen = () => {
        attempt = 0
        ws?.send(JSON.stringify({ type: 'auth', token: auth.token() }))
        if (watchCaseId) ws?.send(JSON.stringify({ type: 'watch_case', caseId: watchCaseId }))
      }
      ws.onmessage = (m) => { try { cb.current(JSON.parse(String(m.data))) } catch { /* ignore */ } }
      ws.onclose = (e) => { if (e.code === 4401) refresh().catch(() => {}); schedule() }
    }
    open()
    return () => { stopped = true; clearTimeout(timer); ws?.close() }
  }, [watchCaseId])
}
