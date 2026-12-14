// WebSocket client: authenticates with the in-memory access token and reconnects with backoff.
import { API_URL, auth, refresh } from './api'

export function connectRealtime(onEvent) {
  let ws, stopped = false, attempt = 0, timer
  const url = API_URL.replace(/^http/, 'ws') + '/ws'
  const open = async () => {
    if (stopped) return
    if (!auth.token()) { try { await refresh() } catch { return schedule() } }
    ws = new WebSocket(url)
    ws.onopen = () => { attempt = 0; ws.send(JSON.stringify({ type: 'auth', token: auth.token() })) }
    ws.onmessage = (m) => { try { onEvent(JSON.parse(m.data)) } catch { /* ignore */ } }
    ws.onclose = (e) => { if (e.code === 4401) refresh().catch(() => {}); schedule() }
  }
  const schedule = () => {
    if (stopped) return
    clearTimeout(timer)
    timer = setTimeout(open, Math.min(30000, 1000 * 2 ** attempt++))
  }
  open()
  return () => { stopped = true; clearTimeout(timer); ws?.close() }
}
