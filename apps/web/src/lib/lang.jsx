import { createContext, useContext, useState } from 'react'

// English / Telugu switch for the navbar and the farmer screens. The choice is remembered on this device.
const Ctx = createContext({ lang: 'en', setLang: () => {} })

const stored = () => {
  try { return localStorage.getItem('hr_lang') === 'te' ? 'te' : 'en' } catch { return 'en' }
}

export function LangProvider({ children }) {
  const [lang, set] = useState(stored)
  const setLang = (l) => { set(l); try { localStorage.setItem('hr_lang', l) } catch { /* private mode */ } }
  return <Ctx.Provider value={{ lang, setLang }}>{children}</Ctx.Provider>
}

export const useLang = () => useContext(Ctx)
