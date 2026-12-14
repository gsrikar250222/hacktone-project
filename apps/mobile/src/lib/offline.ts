// Offline-first helpers: a small cache for GET data and a queue for SOS reports made without signal.
import AsyncStorage from '@react-native-async-storage/async-storage'
import NetInfo from '@react-native-community/netinfo'
import { useEffect, useState } from 'react'
import { ApiError, api, newActionId } from './api'

const P = 'hr_cache:'
export const cache = {
  async get<T>(k: string): Promise<T | null> { const v = await AsyncStorage.getItem(P + k); return v ? (JSON.parse(v).v as T) : null },
  async set(k: string, v: unknown) { await AsyncStorage.setItem(P + k, JSON.stringify({ v, at: Date.now() })) },
  async clear() { const keys = (await AsyncStorage.getAllKeys()).filter((k) => k.startsWith(P) || k === Q); await AsyncStorage.multiRemove(keys) },
}

/** Fetch with cache fallback: returns cached data when offline, and whether it came from cache. */
export async function cachedGet<T>(path: string): Promise<{ data: T; fromCache: boolean }> {
  try {
    const data = await api<T>(path)
    await cache.set(path, data)
    return { data, fromCache: false }
  } catch (e) {
    if (e instanceof ApiError && e.status === 0) {
      const data = await cache.get<T>(path)
      if (data) return { data, fromCache: true }
    }
    throw e
  }
}

export type QueuedSos = { localId: string; createdAt: number; body: Record<string, unknown> }
const Q = 'hr_sos_queue'

export const sosQueue = {
  async all(): Promise<QueuedSos[]> { return JSON.parse((await AsyncStorage.getItem(Q)) || '[]') },
  async add(body: Record<string, unknown>) {
    const items = await sosQueue.all()
    // The draft id travels with the report: if a send times out after the server saved it, the replay
    // returns the same case instead of creating a duplicate.
    const localId = typeof body.clientDraftId === 'string' ? body.clientDraftId : newActionId()
    const item = { localId, createdAt: Date.now(), body: { ...body, clientDraftId: localId } }
    await AsyncStorage.setItem(Q, JSON.stringify([...items, item]))
    return item
  },
  async remove(localId: string) {
    await AsyncStorage.setItem(Q, JSON.stringify((await sosQueue.all()).filter((i) => i.localId !== localId)))
  },
  /** Send every queued report. Returns the ids of cases created. */
  async flush(): Promise<string[]> {
    const created: string[] = []
    for (const item of await sosQueue.all()) {
      try {
        const c = await api<{ id: string }>('/api/v1/cases', { method: 'POST', body: item.body, idempotencyKey: `case-${item.localId}` })
        await sosQueue.remove(item.localId)
        created.push(c.id)
        try { await api(`/api/v1/cases/${c.id}/plan`, { method: 'POST' }) } catch { /* plan can be retried from the case screen */ }
      } catch (e) {
        if (e instanceof ApiError && e.status === 0) break // still offline
        if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 401) await sosQueue.remove(item.localId)
      }
    }
    return created
  },
}

export function useOnline() {
  const [online, setOnline] = useState(true)
  useEffect(() => NetInfo.addEventListener((s) => setOnline(s.isConnected !== false && s.isInternetReachable !== false)), [])
  return online
}
