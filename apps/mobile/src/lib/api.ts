// API client for the mobile app. Access token in memory; refresh token in the device's secure storage.
import AsyncStorage from '@react-native-async-storage/async-storage'
import * as SecureStore from 'expo-secure-store'
import { Platform } from 'react-native'
import type { TokenResponse, User } from '@harvest/shared'

export const API_URL = (process.env.EXPO_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const RT_KEY = 'hr_refresh_token'

const store = {
  get: (k: string) => (Platform.OS === 'web' ? AsyncStorage.getItem(k) : SecureStore.getItemAsync(k)),
  set: (k: string, v: string) => (Platform.OS === 'web' ? AsyncStorage.setItem(k, v) : SecureStore.setItemAsync(k, v)),
  del: (k: string) => (Platform.OS === 'web' ? AsyncStorage.removeItem(k) : SecureStore.deleteItemAsync(k)),
}

let accessToken: string | null = null
let refreshing: Promise<TokenResponse> | null = null
const listeners = new Set<(u: User | null) => void>()
export const onAuthChange = (fn: (u: User | null) => void) => { listeners.add(fn); return () => { listeners.delete(fn) } }
const emit = (u: User | null) => listeners.forEach((fn) => fn(u))

export class ApiError extends Error {
  constructor(public status: number, message: string, public body?: unknown) { super(message) }
}

type Opts = { method?: string; body?: unknown; auth?: boolean; form?: FormData; retried?: boolean; idempotencyKey?: string; headers?: Record<string, string> }

async function send(path: string, o: Opts): Promise<Response> {
  const headers: Record<string, string> = { 'X-Client': 'mobile', ...(o.headers ?? {}) }
  if (o.body !== undefined) headers['Content-Type'] = 'application/json'
  if (o.auth !== false && accessToken) headers.Authorization = `Bearer ${accessToken}`
  // Same key on every retry of the same action: the server replays the first response instead of acting twice.
  if (o.idempotencyKey) headers['Idempotency-Key'] = o.idempotencyKey
  try {
    return await fetch(API_URL + path, { method: o.method ?? 'GET', headers, body: o.form ?? (o.body !== undefined ? JSON.stringify(o.body) : undefined) })
  } catch {
    throw new ApiError(0, 'offline')
  }
}

async function parse<T>(res: Response): Promise<T> {
  const isJson = (res.headers.get('content-type') || '').includes('json')
  const data = isJson ? await res.json() : await res.text()
  if (!res.ok) {
    const d = data as { error?: { message?: string }; detail?: unknown }
    const msg = d?.error?.message || (typeof d?.detail === 'string' ? d.detail : Array.isArray(d?.detail) ? (d.detail as { msg: string }[]).map((x) => x.msg).join(', ') : res.statusText)
    throw new ApiError(res.status, msg || 'Error', data)
  }
  return data as T
}

async function saveTokens(t: TokenResponse) {
  accessToken = t.accessToken
  if (t.refreshToken) await store.set(RT_KEY, t.refreshToken)
  emit(t.user)
}

export async function refresh(): Promise<TokenResponse> {
  if (!refreshing) {
    refreshing = (async () => {
      const rt = await store.get(RT_KEY)
      if (!rt) throw new ApiError(401, 'Not signed in')
      const res = await send('/api/v1/auth/refresh', { method: 'POST', body: { refreshToken: rt }, auth: false })
      if (res.status === 401 || res.status === 403) { await store.del(RT_KEY); accessToken = null; emit(null) }
      const t = await parse<TokenResponse>(res)
      await saveTokens(t)
      return t
    })().finally(() => { refreshing = null })
  }
  return refreshing
}

export async function api<T = unknown>(path: string, o: Opts = {}): Promise<T> {
  let res = await send(path, o)
  if (res.status === 401 && o.auth !== false && !o.retried) {
    try { await refresh() } catch (e) { if (e instanceof ApiError && e.status === 0) throw e }
    if (accessToken) res = await send(path, { ...o, retried: true })
  }
  return parse<T>(res)
}

export const auth = {
  requestOtp: (phone: string, language: string) =>
    api<{ sent: boolean; expiresInSeconds: number; devCode?: string | null }>('/api/v1/auth/otp/request', { method: 'POST', body: { phone, language }, auth: false }),
  async verifyOtp(phone: string, code: string) {
    const t = await api<TokenResponse>('/api/v1/auth/otp/verify', { method: 'POST', body: { phone, code }, auth: false })
    await saveTokens(t)
    return t
  },
  async logout() {
    const rt = await store.get(RT_KEY)
    try { await api('/api/v1/auth/logout', { method: 'POST', body: { refreshToken: rt } }) } catch { /* offline logout still clears */ }
    await store.del(RT_KEY); accessToken = null; emit(null)
  },
  token: () => accessToken,
  hasStoredSession: async () => Boolean(await store.get(RT_KEY)),
}

/** A random id for one user action (a report, an accept, a cancel). Reuse it when retrying that action. */
export const newActionId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`

export const inr = (n: number | null | undefined) => '₹' + Math.round(n ?? 0).toLocaleString('en-IN')
export const toE164 = (s: string) => {
  const d = s.replace(/\D/g, '')
  if (d.length === 10) return '+91' + d
  return '+' + d
}

/** Multipart upload of a local file (recording or photo). Web gets a blob: URI, native a file:// URI. */
export async function upload<T>(path: string, uri: string, name: string, type: string, fields: Record<string, string> = {}): Promise<T> {
  const form = new FormData()
  if (Platform.OS === 'web') {
    const blob = await (await fetch(uri)).blob()
    form.append('file', new File([blob], name, { type: blob.type || type }))
  } else {
    form.append('file', { uri, name, type } as unknown as Blob)
  }
  for (const [k, v] of Object.entries(fields)) form.append(k, v)
  return api<T>(path, { method: 'POST', form })
}
