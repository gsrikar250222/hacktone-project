import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import type { Me, User } from '@harvest/shared'
import { ApiError, api, auth, onAuthChange, refresh } from './api'
import { cache } from './offline'
import { registerPush } from './push'

type AuthState = { user: User | null; me: Me | null; ready: boolean; reloadMe: () => Promise<Me | null>; logout: () => Promise<void> }
const Ctx = createContext<AuthState>({ user: null, me: null, ready: false, reloadMe: async () => null, logout: async () => {} })

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [me, setMe] = useState<Me | null>(null)
  const [ready, setReady] = useState(false)

  const reloadMe = useCallback(async () => {
    try {
      const m = await api<Me>('/api/v1/me')
      setMe(m); setUser(m.user); await cache.set('me', m)
      if (m.user.role) registerPush().catch(() => {})
      return m
    } catch (e) {
      if (e instanceof ApiError && e.status === 0) { const m = await cache.get<Me>('me'); if (m) { setMe(m); setUser(m.user) } return m }
      return null
    }
  }, [])

  useEffect(() => {
    const off = onAuthChange((u) => { setUser(u); if (!u) setMe(null) })
    ;(async () => {
      if (await auth.hasStoredSession()) {
        try { await refresh() } catch { /* offline or expired */ }
        await reloadMe()
      }
      setReady(true)
    })()
    return off
  }, [reloadMe])

  const logout = async () => { await auth.logout(); await cache.clear() }
  return <Ctx.Provider value={{ user, me, ready, reloadMe, logout }}>{children}</Ctx.Provider>
}
export const useAuth = () => useContext(Ctx)
