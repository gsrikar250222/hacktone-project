// Offline action queue for farm records (expenses, harvest plans). Pure logic with injected storage and
// sender so it can be unit-tested with node's own test runner (see src/lib/syncQueue.test.ts).
//
// Guarantees
//  * Every queued action carries a clientId; the server stores one record per clientId, so a retry after a
//    timeout never creates a duplicate.
//  * Offline (status 0): stop and keep everything, try again on the next reconnect.
//  * Server errors (5xx), 408 and 429: keep and retry later with exponential backoff (5 s doubling, max 30 min).
//  * Other 4xx: the server will never accept it as is; keep it marked "failed" with the message so the farmer
//    can see, edit or discard it. Nothing is dropped silently.

export type QueueKind = 'expense' | 'harvest'
export type QueueItem = {
  clientId: string
  kind: QueueKind
  path: string
  method: 'POST'
  body: Record<string, unknown>
  label: string
  createdAt: number
  attempts: number
  nextAt: number
  state: 'pending' | 'failed'
  lastError?: string
}

export interface KV { getItem(k: string): Promise<string | null>; setItem(k: string, v: string): Promise<void> }
export type Sender = (path: string, body: Record<string, unknown>, idempotencyKey: string) => Promise<unknown>
export type SendError = { status: number; message: string }

export const QUEUE_KEY = 'pm_farm_queue_v1'
export const BASE_DELAY_MS = 5_000
export const MAX_DELAY_MS = 30 * 60_000

export const backoff = (attempts: number) => Math.min(MAX_DELAY_MS, BASE_DELAY_MS * 2 ** Math.max(0, attempts - 1))

export const newClientId = (now = Date.now(), rand = Math.random) =>
  `${now.toString(36)}-${rand().toString(36).slice(2, 12)}`.replace(/[^A-Za-z0-9_-]/g, '').padEnd(8, '0')

export function createQueue(kv: KV, now: () => number = Date.now) {
  const read = async (): Promise<QueueItem[]> => JSON.parse((await kv.getItem(QUEUE_KEY)) || '[]')
  const write = (items: QueueItem[]) => kv.setItem(QUEUE_KEY, JSON.stringify(items))

  return {
    all: read,
    async add(kind: QueueKind, path: string, body: Record<string, unknown>, label: string): Promise<QueueItem> {
      const clientId = typeof body.clientId === 'string' ? body.clientId : newClientId(now())
      const item: QueueItem = { clientId, kind, path, method: 'POST', body: { ...body, clientId }, label, createdAt: now(),
        attempts: 0, nextAt: 0, state: 'pending' }
      const items = await read()
      if (!items.some((i) => i.clientId === clientId)) await write([...items, item])
      return item
    },
    async discard(clientId: string) { await write((await read()).filter((i) => i.clientId !== clientId)) },
    async retryNow(clientId: string) {
      await write((await read()).map((i) => (i.clientId === clientId ? { ...i, state: 'pending', nextAt: 0 } : i)))
    },
    /** Send what is due, oldest first. Returns what happened, for the sync screen. */
    async flush(send: Sender): Promise<{ sent: string[]; failed: string[]; offline: boolean; waiting: number }> {
      const sent: string[] = []
      const failed: string[] = []
      let offline = false
      let items = await read()
      for (const item of [...items].sort((a, b) => a.createdAt - b.createdAt)) {
        if (item.state === 'failed' || item.nextAt > now()) continue
        try {
          await send(item.path, item.body, `${item.kind}-${item.clientId}`)
          items = items.filter((i) => i.clientId !== item.clientId)
          sent.push(item.clientId)
        } catch (e) {
          const err = e as SendError
          if (!err || err.status === 0 || err.status === undefined) { offline = true; break }
          const transient = err.status >= 500 || err.status === 408 || err.status === 429 || err.status === 401
          items = items.map((i) => (i.clientId !== item.clientId ? i : transient
            ? { ...i, attempts: i.attempts + 1, nextAt: now() + backoff(i.attempts + 1), lastError: err.message }
            : { ...i, attempts: i.attempts + 1, state: 'failed', lastError: err.message }))
          if (!transient) failed.push(item.clientId)
        }
        await write(items)
      }
      return { sent, failed, offline, waiting: items.length }
    },
  }
}
