import { useEffect, useRef, useState } from 'react'
import { motion, useMotionValue, useScroll, useSpring, useTransform, AnimatePresence } from 'framer-motion'
import confetti from 'canvas-confetti'

/* ════════════════════════════════════════════════════════════
   Hand-drawn SVG produce. Vector = razor sharp at any size (4K too).
   ════════════════════════════════════════════════════════════ */
export function Tomato({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <defs>
        <radialGradient id="tg" cx="35%" cy="35%" r="70%"><stop offset="0%" stopColor="#ff8a6b" /><stop offset="55%" stopColor="#f4432a" /><stop offset="100%" stopColor="#b4200f" /></radialGradient>
      </defs>
      <ellipse cx="32" cy="37" rx="25" ry="22" fill="url(#tg)" />
      <path d="M20 26c4 3 8 3 12 0M32 26c4 3 8 3 12 0" stroke="#c42a16" strokeWidth="1.5" fill="none" opacity=".5" />
      <ellipse cx="23" cy="31" rx="6" ry="4" fill="#fff" opacity=".35" transform="rotate(-25 23 31)" />
      <path d="M32 19l4-6 1 7 7-2-5 6 6 4-8 0-1 6-4-5-4 5-1-6-8 0 6-4-5-6 7 2 1-7z" fill="#2a9853" />
      <path d="M32 19c0-4 1-7 3-9" stroke="#186137" strokeWidth="2.5" strokeLinecap="round" fill="none" />
    </svg>
  )
}
export function Carrot({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <path d="M30 16c-2-6-8-10-12-9 4 2 7 6 9 10M33 16c0-7 2-12 6-14-1 5-2 10-3 14M35 17c4-5 10-7 14-5-4 2-8 4-11 7" fill="#4cb56f" stroke="#1c7a41" strokeWidth="1.5" />
      <path d="M24 18c6-3 14-3 18 1 2 3-12 38-14 41-3 2-7-36-4-42z" fill="#ff8c2a" />
      <path d="M27 26h6M28 34h5M29 42h4M30 50h3" stroke="#d96a0c" strokeWidth="2" strokeLinecap="round" />
      <path d="M27 20c2 8 2 20 2 32" stroke="#ffb36b" strokeWidth="2" strokeLinecap="round" opacity=".7" />
    </svg>
  )
}
export function Onion({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <defs><radialGradient id="og" cx="40%" cy="40%"><stop offset="0%" stopColor="#d58bd0" /><stop offset="100%" stopColor="#7d2a78" /></radialGradient></defs>
      <path d="M32 6c3 8 6 10 14 18 9 9 9 30-14 34C9 54 9 33 18 24c8-8 11-10 14-18z" fill="url(#og)" />
      <path d="M32 10c-6 12-10 22-6 44M32 10c6 12 10 22 6 44M32 10v46" stroke="#f3c9ef" strokeWidth="1.3" fill="none" opacity=".6" />
      <path d="M28 58c2 3 6 3 8 0" stroke="#5d1e59" strokeWidth="1.5" fill="none" />
    </svg>
  )
}
export function Chilli({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <path d="M18 18c10-2 16 4 20 14 4 10 10 18 20 22-14 4-26-4-32-16-4-8-6-14-8-20z" fill="#e02d18" />
      <path d="M22 22c6 0 10 4 13 10" stroke="#ff8a6b" strokeWidth="2.5" strokeLinecap="round" fill="none" opacity=".7" />
      <path d="M18 18c-3-2-5-6-4-10M14 16c3 3 8 4 10 2" stroke="#1c7a41" strokeWidth="3" strokeLinecap="round" fill="none" />
    </svg>
  )
}
export function Mango({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <defs><linearGradient id="mg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stopColor="#ffd36b" /><stop offset="60%" stopColor="#ffa41b" /><stop offset="100%" stopColor="#e0581b" /></linearGradient></defs>
      <path d="M34 12c14 2 22 16 18 30-4 13-18 18-28 12C12 48 10 32 16 22c4-6 10-10 18-10z" fill="url(#mg)" />
      <ellipse cx="26" cy="26" rx="5" ry="8" fill="#fff" opacity=".3" transform="rotate(30 26 26)" />
      <path d="M34 12c4-6 12-8 18-6-4 6-12 8-18 6z" fill="#2a9853" />
      <path d="M34 12l-2-5" stroke="#186137" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  )
}
export function Brinjal({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stopColor="#8b5cf6" /><stop offset="100%" stopColor="#3b1477" /></linearGradient></defs>
      <path d="M26 20c10-4 22 6 26 20 3 12-6 20-16 18-12-2-18-14-18-24 0-6 3-12 8-14z" fill="url(#bg)" />
      <ellipse cx="30" cy="30" rx="4" ry="9" fill="#fff" opacity=".25" transform="rotate(-30 30 30)" />
      <path d="M18 22c2-6 10-8 14-4-2 4-6 6-6 6l-2-4-4 6-2-4z" fill="#2a9853" />
      <path d="M22 18c-2-4-2-8 0-10" stroke="#186137" strokeWidth="3" strokeLinecap="round" fill="none" />
    </svg>
  )
}
export function Banana({ size = 64, className = '' }) {
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className}>
      <path d="M12 14c2 22 14 38 40 38 4 0 4-4 0-5-18-2-28-14-32-32-1-4-8-5-8-1z" fill="#ffd23f" />
      <path d="M16 18c4 16 14 28 32 31" stroke="#e0a800" strokeWidth="2" fill="none" />
      <path d="M12 14l-2-6 5 3z" fill="#6b4f1d" />
    </svg>
  )
}
export function Leaf({ size = 40, className = '', color = '#4cb56f' }) {
  return (
    <svg viewBox="0 0 40 40" width={size} height={size} className={className}>
      <path d="M6 34C6 16 18 6 36 4c-2 18-12 30-30 30z" fill={color} />
      <path d="M6 34L28 12" stroke="#fff" strokeWidth="1.5" opacity=".5" />
    </svg>
  )
}

export const PRODUCE = [Tomato, Carrot, Onion, Chilli, Mango, Brinjal, Banana]

/* ════════════════════════════════════════════════════════════
   Animated farm landscape (hero background). Pure SVG + CSS/SMIL:
   drifting clouds, rotating sun rays, swaying crops, a truck driving
   the road with crates, birds, rising pollen. Scales to 4K crisply.
   ════════════════════════════════════════════════════════════ */
export function FarmScene({ className = '' }) {
  const plants = Array.from({ length: 26 }, (_, i) => ({ x: 20 + i * 62, y: 790 + (i % 3) * 18, s: 0.8 + ((i * 37) % 10) / 25, d: (i % 7) * 0.35 }))
  const rows = Array.from({ length: 9 }, (_, i) => i)
  const pollen = Array.from({ length: 24 }, (_, i) => ({ x: (i * 71) % 1600, d: (i % 8) * 1.1, dur: 7 + (i % 5) }))
  return (
    <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" className={className} aria-hidden>
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#0b1810" /><stop offset="45%" stopColor="#1d3425" /><stop offset="75%" stopColor="#7a5a24" /><stop offset="100%" stopColor="#f5a70f" />
        </linearGradient>
        <radialGradient id="sun" cx="50%" cy="50%" r="50%"><stop offset="0%" stopColor="#fff3c4" /><stop offset="40%" stopColor="#ffd36b" /><stop offset="100%" stopColor="#ffd36b" stopOpacity="0" /></radialGradient>
        <linearGradient id="hill1" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#2e5a33" /><stop offset="100%" stopColor="#1d3425" /></linearGradient>
        <linearGradient id="hill2" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#3f7d3f" /><stop offset="100%" stopColor="#24502c" /></linearGradient>
        <linearGradient id="field" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#2a6b2f" /><stop offset="100%" stopColor="#123f27" /></linearGradient>
        <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stopColor="#0d1a12" stopOpacity=".92" /><stop offset="45%" stopColor="#0d1a12" stopOpacity=".55" /><stop offset="100%" stopColor="#0d1a12" stopOpacity="0" /></linearGradient>
        <path id="road" d="M-200 880 C 300 800, 600 840, 900 790 S 1500 720, 1900 760" />
      </defs>

      <rect width="1600" height="900" fill="url(#sky)" />
      {/* stars fading */}
      {Array.from({ length: 30 }, (_, i) => (
        <circle key={i} cx={(i * 137) % 1600} cy={(i * 53) % 300} r={i % 3 === 0 ? 1.6 : 1} fill="#fff">
          <animate attributeName="opacity" values="0.1;0.8;0.1" dur={`${3 + (i % 4)}s`} begin={`${i * 0.2}s`} repeatCount="indefinite" />
        </circle>
      ))}

      {/* sun + rotating rays */}
      <g transform="translate(1180 560)">
        <g className="animate-[spin_60s_linear_infinite]">
          {Array.from({ length: 18 }, (_, i) => (
            <rect key={i} x="-3" y="-330" width="6" height="140" rx="3" fill="#ffd36b" opacity=".18" transform={`rotate(${i * 20})`} />
          ))}
        </g>
        <circle r="230" fill="url(#sun)" opacity=".7"><animate attributeName="r" values="220;240;220" dur="6s" repeatCount="indefinite" /></circle>
        <circle r="78" fill="#ffe7a1" />
      </g>

      {/* clouds */}
      {[[100, 140, 1, 70], [700, 90, 0.7, 95], [1200, 190, 0.85, 80]].map(([x, y, s, dur], i) => (
        <g key={i} opacity=".22">
          <animateTransform attributeName="transform" type="translate" from={`${x - 300} ${y}`} to={`${x + 1900} ${y}`} dur={`${dur}s`} begin={`-${i * 30}s`} repeatCount="indefinite" />
          <g transform={`scale(${s})`} fill="#f6efe0">
            <ellipse cx="0" cy="0" rx="70" ry="26" /><ellipse cx="45" cy="-18" rx="50" ry="30" /><ellipse cx="-40" cy="-10" rx="40" ry="22" />
          </g>
        </g>
      ))}

      {/* birds */}
      {[0, 1, 2].map((i) => (
        <g key={i}>
          <animateTransform attributeName="transform" type="translate" from={`-100 ${180 + i * 40}`} to={`1800 ${120 + i * 30}`} dur={`${22 + i * 4}s`} begin={`-${i * 7}s`} repeatCount="indefinite" />
          <path d="M0 0 q8 -8 16 0 q8 -8 16 0" stroke="#0d1a12" strokeWidth="2.5" fill="none">
            <animate attributeName="d" values="M0 0 q8 -8 16 0 q8 -8 16 0;M0 0 q8 4 16 0 q8 4 16 0;M0 0 q8 -8 16 0 q8 -8 16 0" dur="0.8s" repeatCount="indefinite" />
          </path>
        </g>
      ))}

      {/* far + mid hills */}
      <path d="M0 620 C 200 540, 420 560, 620 600 S 1000 520, 1250 580 S 1500 560, 1600 590 V900 H0z" fill="url(#hill1)" />
      <path d="M0 690 C 260 620, 520 650, 800 680 S 1300 620, 1600 660 V900 H0z" fill="url(#hill2)" />
      {/* crop rows on the mid hill */}
      {rows.map((i) => (
        <path key={i} d={`M${-50 + i * 30} 900 C ${300 + i * 20} ${720 - i * 4}, ${900 - i * 10} ${700 - i * 3}, 1650 ${690 + i * 6}`} stroke="#5aa64d" strokeWidth="3" fill="none" opacity={0.25 + i * 0.04} />
      ))}
      {/* barn */}
      <g transform="translate(330 618)">
        <path d="M0 40 L40 10 L80 40 V80 H0z" fill="#b4200f" /><path d="M-6 42 L40 4 L86 42" stroke="#f6efe0" strokeWidth="5" fill="none" />
        <rect x="28" y="50" width="24" height="30" fill="#7f2118" /><path d="M28 50 L52 80 M52 50 L28 80" stroke="#f6efe0" strokeWidth="2" />
      </g>
      {/* windmill */}
      <g transform="translate(1440 600)">
        <rect x="-4" y="0" width="8" height="90" fill="#d6d3d1" />
        <g><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="6s" repeatCount="indefinite" />
          {[0, 120, 240].map((r) => <rect key={r} x="-3" y="-55" width="6" height="55" rx="3" fill="#f6efe0" transform={`rotate(${r})`} />)}
        </g>
        <circle r="6" fill="#a8a29e" />
      </g>

      {/* near field */}
      <path d="M0 760 C 400 720, 1000 740, 1600 720 V900 H0z" fill="url(#field)" />
      {/* road + truck */}
      <use href="#road" stroke="#5b4a32" strokeWidth="46" fill="none" />
      <use href="#road" stroke="#f6efe0" strokeWidth="3" strokeDasharray="26 22" fill="none" opacity=".6" />
      <g>
        <animateMotion dur="16s" repeatCount="indefinite" rotate="auto"><mpath href="#road" /></animateMotion>
        <g transform="translate(-70 -52)">
          <rect x="0" y="10" width="90" height="38" rx="4" fill="#f6efe0" />
          {[6, 30, 54].map((x) => <g key={x}><rect x={x} y="0" width="22" height="16" rx="2" fill="#8b5a2b" /><circle cx={x + 6} cy="2" r="4" fill="#f4432a" /><circle cx={x + 15} cy="1" r="4" fill="#ff6a4a" /></g>)}
          <path d="M90 18 h22 l14 14 v16 h-36z" fill="#2a9853" /><rect x="96" y="22" width="14" height="10" rx="2" fill="#bfe9ff" />
          <circle cx="22" cy="50" r="9" fill="#1c1917" /><circle cx="22" cy="50" r="4" fill="#a8a29e" />
          <circle cx="104" cy="50" r="9" fill="#1c1917" /><circle cx="104" cy="50" r="4" fill="#a8a29e" />
        </g>
      </g>
      {/* swaying tomato plants */}
      {plants.map((p, i) => (
        <g key={i} transform={`translate(${p.x} ${p.y}) scale(${p.s})`}>
          <g style={{ transformOrigin: '0px 0px', animation: `sway ${3 + (i % 3)}s ease-in-out ${p.d}s infinite` }}>
            <path d="M0 0 C -4 -30, 4 -60, 0 -90" stroke="#2a6b2f" strokeWidth="4" fill="none" />
            <path d="M0 -30 q -22 -8 -28 -26 q 18 2 28 20z M0 -55 q 22 -6 28 -24 q -18 0 -28 18z M0 -80 q -18 -6 -22 -20 q 14 2 22 14z" fill="#4cb56f" />
            <circle cx="-12" cy="-40" r="8" fill="#f4432a" /><circle cx="12" cy="-64" r="7" fill="#ff6a4a" /><circle cx="-6" cy="-70" r="5" fill="#7fd198" />
          </g>
        </g>
      ))}
      {/* pollen / fireflies */}
      {pollen.map((p, i) => (
        <circle key={i} cx={p.x} cy="900" r={i % 2 ? 2 : 3} fill="#ffe7a1">
          <animate attributeName="cy" values="900;300" dur={`${p.dur}s`} begin={`${p.d}s`} repeatCount="indefinite" />
          <animate attributeName="opacity" values="0;1;0" dur={`${p.dur}s`} begin={`${p.d}s`} repeatCount="indefinite" />
        </circle>
      ))}
      {/* readability gradient for the headline */}
      <rect width="1600" height="900" fill="url(#fade)" />
    </svg>
  )
}

/* Produce floating in the air, drifting with the mouse (parallax). */
export function FloatingProduce({ items, className = '' }) {
  const mx = useMotionValue(0), my = useMotionValue(0)
  const sx = useSpring(mx, { stiffness: 40, damping: 15 }), sy = useSpring(my, { stiffness: 40, damping: 15 })
  useEffect(() => {
    const f = (e) => { mx.set(e.clientX / window.innerWidth - 0.5); my.set(e.clientY / window.innerHeight - 0.5) }
    window.addEventListener('mousemove', f); return () => window.removeEventListener('mousemove', f)
  }, [mx, my])
  return (
    <div className={`pointer-events-none absolute inset-0 ${className}`}>
      {items.map((it, i) => <FloatItem key={i} it={it} i={i} sx={sx} sy={sy} />)}
    </div>
  )
}
function FloatItem({ it, i, sx, sy }) {
  const x = useTransform(sx, (v) => v * it.depth * 60)
  const y = useTransform(sy, (v) => v * it.depth * 60)
  const C = it.C
  return (
    <motion.div style={{ x, y, left: it.left, top: it.top }} className="absolute">
      <motion.div initial={{ opacity: 0, scale: 0, rotate: -40 }} animate={{ opacity: 1, scale: 1, rotate: 0, y: [0, -18, 0] }}
        transition={{ delay: 0.6 + i * 0.12, type: 'spring', y: { duration: 4 + i, repeat: Infinity, ease: 'easeInOut' } }}
        className="drop-shadow-2xl">
        <motion.div animate={{ rotate: [0, it.spin ?? 10, 0, -(it.spin ?? 10), 0] }} transition={{ duration: 8 + i, repeat: Infinity }}>
          <C size={it.size} />
        </motion.div>
      </motion.div>
    </motion.div>
  )
}

/* Intro splash: a seed sprouts, a tomato grows, the logo appears. */
export function Splash() {
  const [show, setShow] = useState(() => { try { return !sessionStorage.getItem('hr-splash') } catch { return true } })
  useEffect(() => {
    if (!show) return
    const t = setTimeout(() => { setShow(false); try { sessionStorage.setItem('hr-splash', '1') } catch { /* ignore */ } }, 2300)
    return () => clearTimeout(t)
  }, [show])
  return (
    <AnimatePresence>
      {show && (
        <motion.div className="fixed inset-0 z-[100] grid place-items-center bg-soil-900" exit={{ clipPath: 'circle(0% at 50% 50%)' }} initial={{ clipPath: 'circle(150% at 50% 50%)' }} transition={{ duration: 0.7, ease: [0.7, 0, 0.3, 1] }}>
          <div className="flex flex-col items-center">
            <svg width="140" height="160" viewBox="0 0 140 160">
              <motion.path d="M20 150 H120" stroke="#5b4a32" strokeWidth="6" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.4 }} />
              <motion.path d="M70 150 C 70 120, 64 100, 70 70" stroke="#4cb56f" strokeWidth="5" fill="none" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.3, duration: 0.6 }} />
              <motion.path d="M68 112 q -26 -6 -34 -26 q 22 0 34 20z" fill="#4cb56f" initial={{ scale: 0 }} animate={{ scale: 1 }} style={{ transformOrigin: '68px 112px' }} transition={{ delay: 0.7, type: 'spring' }} />
              <motion.path d="M70 95 q 26 -6 34 -26 q -22 0 -34 20z" fill="#7fd198" initial={{ scale: 0 }} animate={{ scale: 1 }} style={{ transformOrigin: '70px 95px' }} transition={{ delay: 0.85, type: 'spring' }} />
              <motion.g initial={{ scale: 0 }} animate={{ scale: 1 }} style={{ transformOrigin: '70px 50px' }} transition={{ delay: 1.05, type: 'spring', bounce: 0.6 }}>
                <circle cx="70" cy="50" r="24" fill="#f4432a" /><ellipse cx="62" cy="42" rx="6" ry="4" fill="#fff" opacity=".4" />
                <path d="M70 28l4-6 1 6 6-1-4 5 5 3-7 0-1 5-4-4-4 4-1-5-7 0 5-3-4-5 6 1 1-6z" fill="#2a9853" />
              </motion.g>
            </svg>
            <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.3 }} className="mt-4 font-display text-3xl font-extrabold text-white">
              Harvest Rescue <span className="text-tomato-500">AI</span>
            </motion.div>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.6 }} className="mt-2 text-sm text-stone-400">Save food · Protect farmers · Recover value</motion.div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

/* Scroll progress bar that grows like a vine, with a tomato at its tip */
export function ScrollVine() {
  const { scrollYProgress } = useScroll()
  const w = useSpring(scrollYProgress, { stiffness: 120, damping: 25 })
  const width = useTransform(w, (v) => `${v * 100}%`)
  const rotate = useTransform(w, (v) => v * 720)
  return (
    <div className="pointer-events-none fixed inset-x-0 top-0 z-[60] h-1.5">
      <motion.div style={{ width }} className="relative h-full bg-gradient-to-r from-leaf-600 via-leaf-400 to-sun-400">
        <motion.div style={{ rotate }} className="absolute -right-3 -top-2.5"><Tomato size={22} /></motion.div>
      </motion.div>
    </div>
  )
}

/* 3D tilt card that follows the mouse, with a light sheen */
export function TiltCard({ children, className = '', max = 10 }) {
  const ref = useRef(null)
  const rx = useMotionValue(0), ry = useMotionValue(0), gx = useMotionValue(50), gy = useMotionValue(50)
  const srx = useSpring(rx, { stiffness: 200, damping: 18 }), sry = useSpring(ry, { stiffness: 200, damping: 18 })
  const bg = useTransform([gx, gy], ([x, y]) => `radial-gradient(400px circle at ${x}% ${y}%, rgba(255,255,255,.35), transparent 45%)`)
  const move = (e) => {
    const r = ref.current.getBoundingClientRect()
    const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height
    ry.set((px - 0.5) * max * 2); rx.set(-(py - 0.5) * max * 2); gx.set(px * 100); gy.set(py * 100)
  }
  const leave = () => { rx.set(0); ry.set(0) }
  return (
    <motion.div ref={ref} onMouseMove={move} onMouseLeave={leave} style={{ rotateX: srx, rotateY: sry, transformPerspective: 900 }} className={`group relative ${className}`}>
      {children}
      <motion.div style={{ background: bg }} className="pointer-events-none absolute inset-0 rounded-3xl opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
    </motion.div>
  )
}

/* Button that is pulled toward the cursor */
export function Magnetic({ children, strength = 0.35 }) {
  const ref = useRef(null)
  const x = useMotionValue(0), y = useMotionValue(0)
  const sx = useSpring(x, { stiffness: 250, damping: 15 }), sy = useSpring(y, { stiffness: 250, damping: 15 })
  return (
    <motion.div ref={ref} style={{ x: sx, y: sy }} className="inline-block"
      onMouseMove={(e) => { const r = ref.current.getBoundingClientRect(); x.set((e.clientX - r.left - r.width / 2) * strength); y.set((e.clientY - r.top - r.height / 2) * strength) }}
      onMouseLeave={() => { x.set(0); y.set(0) }}>
      {children}
    </motion.div>
  )
}

/* Vegetable confetti 🍅🥕🧅 */
export function veggieBurst(origin = { y: 0.6 }) {
  try {
    const shapes = ['🍅', '🥕', '🧅', '🥭', '🌶️', '🍆'].map((text) => confetti.shapeFromText({ text, scalar: 2.2 }))
    confetti({ particleCount: 70, spread: 100, origin, shapes, scalar: 2.2, ticks: 220, gravity: 0.9 })
    confetti({ particleCount: 60, spread: 70, origin, colors: ['#f4432a', '#ffc23a', '#4cb56f'] })
  } catch {
    confetti({ particleCount: 120, spread: 80, origin })
  }
}

/* Falling leaves layer */
export function FallingLeaves({ count = 12, className = '' }) {
  return (
    <div className={`pointer-events-none absolute inset-0 overflow-hidden ${className}`}>
      {Array.from({ length: count }, (_, i) => (
        <motion.div key={i} className="absolute" style={{ left: `${(i * 83) % 100}%`, top: -40 }}
          animate={{ y: ['0vh', '120vh'], x: [0, 40, -30, 20], rotate: [0, 180, 360] }}
          transition={{ duration: 12 + (i % 5) * 2, repeat: Infinity, delay: i * 1.3, ease: 'linear' }}>
          <Leaf size={18 + (i % 3) * 8} color={['#4cb56f', '#7fd198', '#ffc23a'][i % 3]} className="opacity-70" />
        </motion.div>
      ))}
    </div>
  )
}
