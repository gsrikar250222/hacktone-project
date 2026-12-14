import { createContext, useContext, useEffect, useState } from 'react'
import { apiEnabled, auth, onAuthChange, refresh } from './api'

const Ctx = createContext({ user: null, ready: true })

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(!apiEnabled)
  useEffect(() => {
    const off = onAuthChange(setUser)
    if (apiEnabled) refresh().catch(() => {}).finally(() => setReady(true))
    return off
  }, [])
  return <Ctx.Provider value={{ user, ready, setUser, logout: auth.logout }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
export const isFpoRole = (u) => ['fpo_admin', 'fpo_staff', 'super_admin'].includes(u?.role)
