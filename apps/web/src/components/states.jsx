import { useEffect, useState } from 'react'
import { Inbox, RefreshCw, ServerOff, WifiOff } from 'lucide-react'

/* Loading, empty, error and not-connected states shared by every dashboard. */

/** Skeleton rows. The free API host sleeps when idle, so after a few seconds we say why it is slow. */
export function Loading({ rows = 3 }) {
  const [slow, setSlow] = useState(false)
  useEffect(() => { const t = setTimeout(() => setSlow(true), 5000); return () => clearTimeout(t) }, [])
  return (
    <div className="grid gap-4" role="status" aria-label="Loading">
      {slow && <p className="text-sm text-stone-500">The server is waking up. The first load can take up to a minute.</p>}
      {Array.from({ length: rows }).map((_, i) => <div key={i} className="h-24 animate-pulse rounded-2xl bg-stone-200" />)}
    </div>
  )
}

export function ErrorState({ error, retry }) {
  return (
    <div role="alert" className="flex items-center gap-3 rounded-2xl border border-tomato-200 bg-tomato-50 p-4 text-tomato-800">
      <WifiOff size={18} className="shrink-0" /> <span className="flex-1">{error}</span>
      {retry && <button onClick={retry} className="inline-flex items-center gap-1 rounded-lg bg-white px-3 py-1.5 text-sm font-semibold"><RefreshCw size={14} /> Retry</button>}
    </div>
  )
}

export function Empty({ children, icon: Icon = Inbox }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-stone-300 p-6 text-center text-sm text-stone-500">
      <Icon size={20} className="text-stone-400" />
      <div>{children}</div>
    </div>
  )
}

export function NotConnected() {
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-sun-300 bg-sun-300/20 p-4 text-sm text-soil-900">
      <ServerOff size={18} className="mt-0.5 shrink-0" />
      <p>This website is not connected to the Panta Mitra server, so there is nothing to show. The site owner sets
        <code className="mx-1 rounded bg-white px-1">VITE_API_URL</code> and rebuilds the site.</p>
    </div>
  )
}
