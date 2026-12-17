import { Navigate } from 'react-router-dom'
import { LogOut } from 'lucide-react'
import { apiEnabled } from '../lib/api'
import { useAuth } from '../lib/auth'
import { homeFor } from '../lib/roles'
import { Loading, NotConnected } from './states'

/* Layout and access rules for the farmer and buyer dashboards. */

export function Page({ eyebrow, title, sub, actions, children }) {
  return (
    <section className="mx-auto max-w-7xl px-4 pb-24 pt-28 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          {eyebrow && <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">{eyebrow}</div>}
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-soil-900 sm:text-4xl">{title}</h1>
          {sub && <p className="mt-1 text-stone-600">{sub}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <div className="mt-6">{children}</div>
    </section>
  )
}

export function SignOut() {
  const { user, logout } = useAuth()
  return (
    <button onClick={() => logout()} className="inline-flex items-center gap-1.5 rounded-full bg-white px-3 py-1.5 text-sm font-semibold shadow-sm">
      <LogOut size={14} /> {user?.name || user?.phone || 'Sign out'}
    </button>
  )
}

/**
 * Renders children(user) only for a signed-in user whose role is `role`, or who has no role yet (they are
 * onboarding into it). Everyone else is sent to their own dashboard.
 */
export function RoleGate({ role, title, children }) {
  const { user, ready } = useAuth()
  if (!apiEnabled) return <Page title={title}><NotConnected /></Page>
  if (!ready) return <Page title={title}><Loading /></Page>
  if (!user) return <Navigate to="/login" replace />
  if (user.role && user.role !== role) return <Navigate to={homeFor(user)} replace />
  return children(user)
}

export const Kpi = ({ label, value, hint, tone = 'text-soil-900' }) => (
  <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
    <div className={`font-display text-2xl font-extrabold sm:text-3xl ${tone}`}>{value}</div>
    <div className="mt-1 text-sm text-stone-600">{label}</div>
    {hint && <div className="mt-1 text-xs text-stone-400">{hint}</div>}
  </div>
)

export const Panel = ({ title, right, children, className = '' }) => (
  <div className={`rounded-2xl border border-stone-200 bg-white p-5 shadow-sm ${className}`}>
    {(title || right) && <div className="mb-3 flex items-center justify-between gap-2"><h2 className="text-lg font-bold text-soil-900">{title}</h2>{right}</div>}
    {children}
  </div>
)

export const Badge = ({ children, tone = 'bg-stone-100 text-stone-700' }) => (
  <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${tone}`}>{children}</span>
)

export const Btn = ({ children, busy, tone = 'dark', className = '', ...p }) => {
  const cls = tone === 'dark' ? 'bg-soil-900 text-white hover:bg-soil-700' : tone === 'green' ? 'bg-leaf-600 text-white hover:bg-leaf-700'
    : tone === 'red' ? 'bg-tomato-100 text-tomato-700 hover:bg-tomato-200' : 'bg-stone-100 text-soil-900 hover:bg-stone-200'
  return (
    <button {...p} disabled={busy || p.disabled}
      className={`inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold transition disabled:opacity-50 ${cls} ${className}`}>
      {busy ? 'Please wait…' : children}
    </button>
  )
}

export const field = 'w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-leaf-500'

export function Field({ label, children, hint }) {
  return (
    <label className="block text-sm">
      <span className="font-semibold text-soil-900">{label}</span>
      <div className="mt-1">{children}</div>
      {hint && <span className="mt-1 block text-xs text-stone-500">{hint}</span>}
    </label>
  )
}
