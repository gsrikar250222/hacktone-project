import { useEffect, useRef, useState } from 'react'
import { animate, motion, useInView } from 'framer-motion'
import { Link, NavLink } from 'react-router-dom'
import { Menu, X, Sparkles } from 'lucide-react'
import { useStore } from '../lib/store'

/** Fade + rise when scrolled into view */
export function Reveal({ children, delay = 0, y = 24, className = '' }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-60px' }}
      transition={{ duration: 0.6, delay, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  )
}

/** Word-by-word animated headline */
export function SplitText({ text, className = '', delay = 0, highlight = [] }) {
  const words = text.split(' ')
  return (
    <span className={className} aria-label={text}>
      {words.map((w, i) => (
        <span key={i} className="inline-block overflow-hidden align-bottom pb-[0.08em]">
          <motion.span
            aria-hidden
            className={`inline-block ${highlight.includes(i) ? 'text-shimmer' : ''}`}
            initial={{ y: '110%' }}
            animate={{ y: 0 }}
            transition={{ duration: 0.7, delay: delay + i * 0.06, ease: [0.22, 1, 0.36, 1] }}
          >
            {w}&nbsp;
          </motion.span>
        </span>
      ))}
    </span>
  )
}

/** Number that counts up when visible */
export function CountUp({ to, prefix = '', suffix = '', duration = 1.6, decimals = 0, className = '' }) {
  const ref = useRef(null)
  const inView = useInView(ref, { once: true })
  const [v, setV] = useState(0)
  useEffect(() => {
    if (!inView) return
    const c = animate(0, to, { duration, ease: 'easeOut', onUpdate: setV })
    return () => c.stop()
  }, [inView, to, duration])
  return (
    <span ref={ref} className={className}>
      {prefix}{v.toLocaleString('en-IN', { maximumFractionDigits: decimals, minimumFractionDigits: decimals })}{suffix}
    </span>
  )
}

/** Animated money value that tweens when the number changes (used for replanning) */
export function Money({ value, className = '' }) {
  const [v, setV] = useState(value)
  const prev = useRef(value)
  useEffect(() => {
    const c = animate(prev.current, value, { duration: 0.9, ease: 'easeOut', onUpdate: setV })
    prev.current = value
    return () => c.stop()
  }, [value])
  return <span className={className}>₹{Math.round(v).toLocaleString('en-IN')}</span>
}

/**
 * Slot for realistic AI video (Higgsfield or Runway).
 * Drop an optimized clip at /public/media/<name>.mp4 plus a poster <name>.jpg (npm run videos:optimize).
 * - The animated illustration (children) shows until the clip can play, and stays if the file is missing.
 * - Videos load only when near the viewport and pause when scrolled away.
 * - With reduced motion or data saver on, only the still poster is shown.
 */
export function MediaSlot({ src, type = 'video', prompt, poster, eager = false, className = '', overlay = '', children }) {
  const ref = useRef(null)
  const videoRef = useRef(null)
  const [failed, setFailed] = useState(false)
  const [ready, setReady] = useState(false)
  const [posterReady, setPosterReady] = useState(false)
  const [near, setNear] = useState(eager)
  const [visible, setVisible] = useState(eager)
  const posterSrc = poster ?? (src && type === 'video' ? src.replace(/\.mp4$/, '.jpg') : undefined)
  const stillOnly = useStillOnly()

  useEffect(() => {
    const el = ref.current
    if (!el || typeof IntersectionObserver === 'undefined') { setNear(true); setVisible(true); return }
    const io = new IntersectionObserver(([e]) => {
      setVisible(e.isIntersecting)
      if (e.isIntersecting) setNear(true)
    }, { rootMargin: '300px 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  useEffect(() => {
    const v = videoRef.current
    if (!v || !ready) return
    if (visible) v.play?.().catch(() => {})
    else v.pause?.()
  }, [visible, ready])

  if (!src || failed) {
    return <div ref={ref} className={`overflow-hidden ${className}`} data-video-prompt={prompt}>{children}</div>
  }
  const showMedia = ready || posterReady
  return (
    <div ref={ref} className={`overflow-hidden ${className}`} data-video-prompt={prompt}>
      {!showMedia && children}
      {type === 'video' && posterSrc && (
        <img src={posterSrc} alt="" aria-hidden="true" decoding="async" loading={eager ? 'eager' : 'lazy'}
          onLoad={() => setPosterReady(true)} onError={() => stillOnly && setFailed(true)}
          className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-700 ${posterReady && !ready ? 'opacity-100' : 'opacity-0'}`} />
      )}
      {type === 'video'
        ? near && !stillOnly && (
          <video ref={videoRef} src={src} autoPlay muted loop playsInline preload="auto" aria-hidden="true"
            onError={() => setFailed(true)} onCanPlay={() => setReady(true)}
            className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-1000 ${ready ? 'opacity-100' : 'opacity-0'}`} />
        )
        : <img src={src} alt={prompt} loading={eager ? 'eager' : 'lazy'} onError={() => setFailed(true)} onLoad={() => setReady(true)} className="absolute inset-0 h-full w-full object-cover" />}
      {showMedia && overlay && <div className={`absolute inset-0 ${overlay}`} />}
    </div>
  )
}

/** True when the visitor asked for less motion or less data: show posters instead of video. */
function useStillOnly() {
  const [still, setStill] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    const saveData = navigator.connection?.saveData === true
    const update = () => setStill(saveData || !!mq?.matches)
    update()
    mq?.addEventListener?.('change', update)
    return () => mq?.removeEventListener?.('change', update)
  }, [])
  return still
}

export function Logo({ dark = false }) {
  return (
    <Link to="/" className="flex items-center gap-2 group">
      <motion.div
        whileHover={{ rotate: -12, scale: 1.08 }}
        className="relative grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-tomato-500 to-tomato-700 shadow-lg shadow-tomato-500/30"
      >
        <span className="text-lg">🍅</span>
        <span className="absolute -right-1 -top-1 h-3 w-3 rounded-full bg-leaf-400 ring-2 ring-white" />
      </motion.div>
      <span className={`font-display text-lg font-extrabold tracking-tight ${dark ? 'text-white' : 'text-soil-900'}`}>
        Harvest Rescue <span className="text-tomato-500">AI</span>
      </span>
    </Link>
  )
}

const NAV = [
  { to: '/', label: 'Home', end: true },
  { to: '/demo', label: 'Live demo' },
  { to: '/farmer', label: 'Farmer app' },
  { to: '/buyer', label: 'Buyer app' },
  { to: '/dashboard', label: 'FPO dashboard' },
]

export function Navbar() {
  const [open, setOpen] = useState(false)
  const { lang, setLang } = useStore()
  return (
    <header className="fixed inset-x-0 top-0 z-50">
      <div className="mx-auto mt-3 flex max-w-7xl items-center justify-between rounded-2xl border border-white/60 bg-white/70 px-4 py-2.5 shadow-sm backdrop-blur-xl sm:px-5">
        <Logo />
        <nav className="hidden items-center gap-1 md:flex">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end}
              className={({ isActive }) => `relative rounded-lg px-3 py-1.5 text-sm font-medium transition ${isActive ? 'text-soil-900' : 'text-stone-500 hover:text-soil-900'}`}>
              {({ isActive }) => (<>
                {isActive && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-lg bg-leaf-100" transition={{ type: 'spring', bounce: 0.25 }} />}
                <span className="relative">{n.label}</span>
              </>)}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          <button onClick={() => setLang(lang === 'en' ? 'te' : 'en')}
            className="rounded-lg border border-stone-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-stone-700 hover:border-leaf-400">
            {lang === 'en' ? 'తెలుగు' : 'English'}
          </button>
          <Link to="/demo" className="hidden items-center gap-1.5 rounded-xl bg-soil-900 px-3.5 py-2 text-sm font-semibold text-white shadow hover:bg-soil-700 sm:flex">
            <Sparkles size={15} /> Try it
          </Link>
          <button className="md:hidden" onClick={() => setOpen(!open)} aria-label="Menu">{open ? <X /> : <Menu />}</button>
        </div>
      </div>
      {open && (
        <motion.nav initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }}
          className="mx-3 mt-2 grid gap-1 rounded-2xl border bg-white p-2 shadow-lg md:hidden">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} onClick={() => setOpen(false)}
              className={({ isActive }) => `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? 'bg-leaf-100' : ''}`}>{n.label}</NavLink>
          ))}
        </motion.nav>
      )}
    </header>
  )
}

/** Realistic phone shell for the mobile app screens */
export function PhoneFrame({ children, className = '', label }) {
  return (
    <div className={`relative ${className}`}>
      {label && <div className="mb-3 text-center text-xs font-semibold uppercase tracking-widest text-stone-500">{label}</div>}
      <div className="relative mx-auto h-[720px] w-[360px] rounded-[3rem] bg-soil-900 p-3 shadow-2xl shadow-soil-900/40 ring-1 ring-black/10">
        <div className="absolute left-1/2 top-5 z-30 h-6 w-28 -translate-x-1/2 rounded-full bg-black" />
        <div className="relative h-full w-full overflow-hidden rounded-[2.4rem] bg-[#f6f8f4]">
          {children}
        </div>
      </div>
    </div>
  )
}

export function StatusBar({ dark = false }) {
  return (
    <div className={`flex items-center justify-between px-7 pb-1 pt-3.5 text-[11px] font-semibold ${dark ? 'text-white' : 'text-soil-900'}`}>
      <span>9:41</span>
      <span className="flex items-center gap-1">4G <span className="inline-block h-2.5 w-5 rounded-sm border border-current p-[1px]"><span className="block h-full w-3/4 rounded-[1px] bg-current" /></span></span>
    </div>
  )
}

export function Footer() {
  return (
    <footer className="bg-soil-900 text-stone-300">
      <div className="mx-auto grid max-w-7xl gap-10 px-6 py-14 md:grid-cols-4">
        <div className="md:col-span-2">
          <Logo dark />
          <p className="mt-4 max-w-sm text-sm text-stone-400">
            An SOS app that connects farmers whose sale has failed with buyers who need produce — in minutes, with the money math done for them.
          </p>
          <p className="mt-6 text-xs text-stone-500">Hackathon prototype. Buyer names, prices and case numbers in the app are demo data.</p>
        </div>
        <div>
          <div className="mb-3 text-sm font-semibold text-white">Product</div>
          <ul className="space-y-2 text-sm">
            <li><Link to="/farmer" className="hover:text-white">Farmer app</Link></li>
            <li><Link to="/buyer" className="hover:text-white">Buyer app</Link></li>
            <li><Link to="/dashboard" className="hover:text-white">FPO dashboard</Link></li>
            <li><Link to="/how-it-works" className="hover:text-white">How it works</Link></li>
            <li><Link to="/fpos" className="hover:text-white">For FPOs</Link></li>
            <li><Link to="/impact" className="hover:text-white">Impact</Link></li>
          </ul>
        </div>
        <div>
          <div className="mb-3 text-sm font-semibold text-white">Data sources</div>
          <ul className="space-y-2 text-sm">
            <li>AGMARKNET / data.gov.in mandi prices</li>
            <li>OpenStreetMap routing</li>
            <li>NABCONS 2022 loss study</li>
          </ul>
          <div className="mb-3 mt-6 text-sm font-semibold text-white">Company</div>
          <ul className="space-y-2 text-sm">
            <li><Link to="/about" className="hover:text-white">About</Link></li>
            <li><Link to="/contact" className="hover:text-white">Contact</Link></li>
            <li><Link to="/privacy" className="hover:text-white">Privacy</Link></li>
            <li><Link to="/terms" className="hover:text-white">Terms</Link></li>
          </ul>
        </div>
      </div>
    </footer>
  )
}
