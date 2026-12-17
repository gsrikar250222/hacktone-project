// Thin client for the Panta Mitra API (apps/api).
// The access token lives only in memory; the refresh token is an httpOnly cookie set by the API.
// The API base URL is set at build time with VITE_API_URL (apps/web/.env.production holds the live default).
// Without it, apiEnabled is false and every signed-in page says the site is not connected; no sample data is shown.

export const API_URL = (import.meta.env.VITE_API_URL || '').trim().replace(/\/$/, '')
export const apiEnabled = Boolean(API_URL)

let accessToken = null
let refreshing = null
const listeners = new Set()

export const onAuthChange = (fn) => { listeners.add(fn); return () => listeners.delete(fn) }
const emit = (user) => listeners.forEach((fn) => fn(user))

export class ApiError extends Error {
  constructor(status, message, body) { super(message); this.status = status; this.body = body }
}

async function raw(path, { method = 'GET', body, headers = {}, auth = true } = {}) {
  const h = { ...headers }
  if (body !== undefined && !(body instanceof FormData)) h['Content-Type'] = 'application/json'
  if (auth && accessToken) h.Authorization = `Bearer ${accessToken}`
  let res
  try {
    res = await fetch(API_URL + path, {
      method, headers: h, credentials: 'include',
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, navigator.onLine === false ? 'You are offline' : 'Cannot reach the server')
  }
  return res
}

async function parse(res) {
  const type = res.headers.get('content-type') || ''
  const data = type.includes('json') ? await res.json() : await res.text()
  if (!res.ok) {
    const msg = data?.error?.message || (typeof data?.detail === 'string' ? data.detail : null) ||
      (Array.isArray(data?.detail) ? data.detail.map((d) => d.msg).join(', ') : null) || res.statusText
    throw new ApiError(res.status, msg, data)
  }
  return data
}

export async function refresh() {
  if (!refreshing) {
    refreshing = raw('/api/v1/auth/refresh', { method: 'POST', auth: false })
      .then(parse)
      .then((t) => { accessToken = t.accessToken; emit(t.user); return t })
      .catch((e) => { accessToken = null; emit(null); throw e })
      .finally(() => { refreshing = null })
  }
  return refreshing
}

export async function api(path, opts = {}) {
  let res = await raw(path, opts)
  if (res.status === 401 && opts.auth !== false && !opts._retried) {
    try { await refresh() } catch { /* fall through with the 401 */ }
    if (accessToken) res = await raw(path, { ...opts, _retried: true })
  }
  return parse(res)
}

export const auth = {
  /** Which sign-in methods the server has on ({ googleClientId, phoneOtp }). */
  config: () => api('/api/v1/auth/config', { auth: false }),
  /** Sign in with a Google Identity Services ID token (the `credential` from the Google button). */
  async google(credential) {
    const t = await api('/api/v1/auth/google', { method: 'POST', body: { credential }, auth: false })
    accessToken = t.accessToken
    emit(t.user)
    return t
  },
  // Phone OTP: used only by the local developer sign-in (npm run dev) and the end-to-end tests.
  requestOtp: (phone, language) => api('/api/v1/auth/otp/request', { method: 'POST', body: { phone, language }, auth: false }),
  async verifyOtp(phone, code) {
    const t = await api('/api/v1/auth/otp/verify', { method: 'POST', body: { phone, code }, auth: false })
    accessToken = t.accessToken
    emit(t.user)
    return t
  },
  async logout() {
    try { await api('/api/v1/auth/logout', { method: 'POST' }) } finally { accessToken = null; emit(null) }
  },
  token: () => accessToken,
  /** The API answered with a fresh user (e.g. after onboarding set a role): update everyone listening. */
  setUser: (user) => emit(user),
}

/** Idempotent POST/PUT/PATCH: the API dedupes retries that carry the same key. */
export const newKey = () => (globalThis.crypto?.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`)
export const send = (path, method, body) => api(path, { method, body, headers: { 'Idempotency-Key': newKey() } })

export const fmtINR = (n) => '₹' + Math.round(n ?? 0).toLocaleString('en-IN')
