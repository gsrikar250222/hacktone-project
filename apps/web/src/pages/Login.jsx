import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useNavigate } from 'react-router-dom'
import { Loader2, Phone, ShieldCheck, Sprout, Store, Clock, Truck, WifiOff } from 'lucide-react'
import { apiEnabled, auth } from '../lib/api'
import { isFpoRole, useAuth } from '../lib/auth'

const T = {
  en: {
    title: 'Sign in', lang: 'Choose your language', phone: 'Mobile number', send: 'Send code',
    code: 'Enter the 6-digit code sent to', verify: 'Verify', role: 'Who are you?', farmer: 'Farmer',
    farmerSub: 'My produce sale failed', buyer: 'Buyer', buyerSub: 'I buy produce in bulk', transporter: 'Transporter', transporterSub: 'I own trucks and carry produce', change: 'Change number',
    pending: 'Thanks! Your FPO will verify your business before loads are sent to you.',
    mobileOnly: 'Farmers and buyers use the Harvest Rescue mobile app. This website sign-in is for FPO staff.',
    offline: 'You are offline. Connect to the internet to sign in.', notConfigured: 'Sign-in is not available on the demo site.',
    resend: 'Resend code',
  },
  te: {
    title: 'లాగిన్', lang: 'మీ భాషను ఎంచుకోండి', phone: 'మొబైల్ నంబర్', send: 'కోడ్ పంపండి',
    code: 'పంపిన 6 అంకెల కోడ్ నమోదు చేయండి', verify: 'ధృవీకరించండి', role: 'మీరు ఎవరు?', farmer: 'రైతు',
    farmerSub: 'నా పంట అమ్మకం విఫలమైంది', buyer: 'కొనుగోలుదారు', buyerSub: 'నేను పెద్ద మొత్తంలో కొంటాను', transporter: 'రవాణాదారు', transporterSub: 'నాకు లారీలు ఉన్నాయి, పంటను తరలిస్తాను', change: 'నంబర్ మార్చండి',
    pending: 'ధన్యవాదాలు! మీ వ్యాపారాన్ని FPO ధృవీకరించిన తర్వాత లోడ్లు పంపబడతాయి.',
    mobileOnly: 'రైతులు మరియు కొనుగోలుదారులు హార్వెస్ట్ రెస్క్యూ మొబైల్ యాప్ ఉపయోగిస్తారు. ఈ వెబ్‌సైట్ లాగిన్ FPO సిబ్బంది కోసం.',
    offline: 'మీరు ఆఫ్‌లైన్‌లో ఉన్నారు. లాగిన్ కోసం ఇంటర్నెట్‌కు కనెక్ట్ అవ్వండి.', notConfigured: 'డెమో సైట్‌లో లాగిన్ అందుబాటులో లేదు.',
    resend: 'కోడ్ మళ్ళీ పంపండి',
  },
}

const toE164 = (s) => {
  const d = s.replace(/\D/g, '')
  return d.length === 10 ? '+91' + d : d.startsWith('91') && d.length === 12 ? '+' + d : s.startsWith('+') ? '+' + d : '+' + d
}

export default function Login() {
  const nav = useNavigate()
  const { user } = useAuth()
  const [lang, setLang] = useState(() => localStorage.getItem('hr_lang') || null)
  const [step, setStep] = useState('phone')
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [online, setOnline] = useState(navigator.onLine)
  const t = T[lang || 'en']

  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false)
    window.addEventListener('online', on); window.addEventListener('offline', off)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', off) }
  }, [])

  useEffect(() => {
    if (user && isFpoRole(user)) nav('/dashboard')
    else if (user?.role === 'transporter') nav('/transporter')
    else if (user && !user.role) setStep('role')
    else if (user) setStep('mobileOnly')
  }, [user, nav])

  const run = async (fn) => {
    setBusy(true); setErr('')
    try { await fn() } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  const pick = (l) => { setLang(l); localStorage.setItem('hr_lang', l) }

  return (
    <section className="grid min-h-screen place-items-center bg-soil-900 px-6 pb-16 pt-28 text-white grid-bg">
      <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} className="w-full max-w-md rounded-3xl border border-white/10 bg-white/5 p-8 backdrop-blur" lang={lang || 'en'}>
        <div className="flex items-center gap-2 text-sun-400"><ShieldCheck size={18} /><span className="text-sm font-semibold uppercase tracking-widest">Harvest Rescue</span></div>
        <h1 className="mt-3 text-3xl font-extrabold">{t.title}</h1>
        {!apiEnabled && <p className="mt-4 rounded-2xl bg-sun-400/15 p-4 text-sm text-sun-300">{t.notConfigured}</p>}
        {!online && <p role="status" className="mt-4 flex items-center gap-2 rounded-2xl bg-tomato-500/20 p-4 text-sm"><WifiOff size={16} /> {t.offline}</p>}

        <AnimatePresence mode="wait">
          {!lang ? (
            <motion.div key="lang" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mt-6">
              <p className="text-white/70">Choose your language · మీ భాషను ఎంచుకోండి</p>
              <div className="mt-4 grid grid-cols-2 gap-3">
                <button onClick={() => pick('te')} className="min-h-[56px] rounded-2xl bg-white/10 text-xl font-bold te hover:bg-white/20">తెలుగు</button>
                <button onClick={() => pick('en')} className="min-h-[56px] rounded-2xl bg-white/10 text-xl font-bold hover:bg-white/20">English</button>
              </div>
            </motion.div>
          ) : step === 'phone' ? (
            <motion.form key="phone" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mt-6"
              onSubmit={(e) => { e.preventDefault(); run(async () => { await auth.requestOtp(toE164(phone), lang); setStep('code') }) }}>
              <label className="text-sm text-white/70" htmlFor="phone">{t.phone}</label>
              <div className="mt-2 flex items-center gap-2 rounded-2xl bg-white/10 px-4">
                <Phone size={18} className="text-white/50" /><span className="text-white/60">+91</span>
                <input id="phone" inputMode="tel" autoComplete="tel" required value={phone} onChange={(e) => setPhone(e.target.value)}
                  className="min-h-[52px] flex-1 bg-transparent text-lg outline-none" placeholder="98765 43210" />
              </div>
              <Btn busy={busy} disabled={!apiEnabled || !online}>{t.send}</Btn>
              <button type="button" onClick={() => setLang(null)} className="mt-3 text-sm text-white/50 underline">{lang === 'te' ? 'English' : 'తెలుగు'}</button>
            </motion.form>
          ) : step === 'code' ? (
            <motion.form key="code" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mt-6"
              onSubmit={(e) => { e.preventDefault(); run(() => auth.verifyOtp(toE164(phone), code)) }}>
              <label className="text-sm text-white/70" htmlFor="code">{t.code} {toE164(phone)}</label>
              <input id="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} required value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                className="mt-2 min-h-[56px] w-full rounded-2xl bg-white/10 text-center font-mono text-3xl tracking-[0.5em] outline-none" />
              <Btn busy={busy} disabled={code.length !== 6}>{t.verify}</Btn>
              <div className="mt-3 flex justify-between text-sm text-white/50">
                <button type="button" className="underline" onClick={() => { setStep('phone'); setCode('') }}>{t.change}</button>
                <button type="button" className="underline" onClick={() => run(() => auth.requestOtp(toE164(phone), lang))}>{t.resend}</button>
              </div>
            </motion.form>
          ) : step === 'role' ? (
            <motion.div key="role" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="mt-6">
              <p className="text-white/70">{t.role}</p>
              <div className="mt-4 grid gap-3">
                <RoleCard icon={Sprout} title={t.farmer} sub={t.farmerSub} onClick={() => setStep('mobileOnly')} />
                <RoleCard icon={Store} title={t.buyer} sub={t.buyerSub} onClick={() => setStep('mobileOnly')} />
                <RoleCard icon={Truck} title={t.transporter} sub={t.transporterSub} onClick={() => nav('/transporter')} />
              </div>
            </motion.div>
          ) : (
            <motion.div key="mobile" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-6 flex gap-3 rounded-2xl bg-white/10 p-4 text-sm">
              <Clock size={18} className="shrink-0 text-sun-400" /><span>{user?.role === 'buyer' ? t.pending : t.mobileOnly}</span>
            </motion.div>
          )}
        </AnimatePresence>
        {err && <p role="alert" className="mt-4 rounded-xl bg-tomato-500/20 p-3 text-sm">{err}</p>}
      </motion.div>
    </section>
  )
}

function Btn({ busy, disabled, children }) {
  return (
    <button disabled={busy || disabled} className="mt-5 flex min-h-[52px] w-full items-center justify-center gap-2 rounded-2xl bg-tomato-500 text-lg font-bold shadow-lg shadow-tomato-500/30 transition hover:bg-tomato-600 disabled:opacity-50">
      {busy && <Loader2 size={18} className="animate-spin" />}{children}
    </button>
  )
}

function RoleCard({ icon: Icon, title, sub, onClick }) {
  return (
    <button onClick={onClick} className="flex min-h-[64px] items-center gap-4 rounded-2xl bg-white/10 p-4 text-left hover:bg-white/20">
      <span className="grid h-11 w-11 place-items-center rounded-xl bg-leaf-500"><Icon size={20} /></span>
      <span><span className="block font-bold">{title}</span><span className="block text-sm text-white/60">{sub}</span></span>
    </button>
  )
}

