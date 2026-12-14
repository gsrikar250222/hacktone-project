import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Camera, CheckCircle2, LayoutDashboard, Mail, MapPin, RefreshCw, Siren, Split, Truck, Users } from 'lucide-react'
import { Reveal } from '../components/ui'
import { Tomato } from '../components/farm'
import { ApiError, api, apiEnabled, fmtINR } from '../lib/api'

/* Content pages: How it works, For FPOs, Impact, About, Contact, Privacy, Terms, 404. */

function Page({ eyebrow, title, intro, children }) {
  return (
    <div className="mx-auto max-w-4xl px-6 pb-24 pt-32">
      <Reveal>
        {eyebrow && <div className="text-sm font-semibold uppercase tracking-widest text-leaf-700">{eyebrow}</div>}
        <h1 className="mt-2 text-4xl font-extrabold tracking-tight text-soil-900 sm:text-5xl">{title}</h1>
        {intro && <p className="mt-4 max-w-2xl text-lg text-stone-600">{intro}</p>}
      </Reveal>
      <div className="mt-12 space-y-10">{children}</div>
    </div>
  )
}

function Section({ title, children }) {
  return (
    <Reveal>
      <section>
        <h2 className="text-2xl font-bold text-soil-900">{title}</h2>
        <div className="prose-sm mt-3 space-y-3 text-stone-600">{children}</div>
      </section>
    </Reveal>
  )
}

export function HowItWorksPage() {
  const steps = [
    { icon: Siren, title: 'The farmer taps SOS', body: 'They say what happened in Telugu or English. Speech-to-text fills in the report and the farmer can fix any word before sending.' },
    { icon: Camera, title: 'One photo, a grade suggestion', body: 'A vision model suggests how much of the lot is Grade A, B and C, with how sure it is. The farmer can change it; both numbers are kept.' },
    { icon: Split, title: 'DARE splits the lot', body: 'The engine only uses real, verified buyer offers with spare capacity. It removes anyone who cannot receive in time and splits the lot to earn the most after transport and handling.' },
    { icon: CheckCircle2, title: 'Compare, then accept', body: 'The plan is shown next to what dumping at the local mandi would pay today, from AGMARKNET prices. If no plan beats the mandi, the app says so.' },
    { icon: RefreshCw, title: 'A buyer cancels? Re-plan', body: 'The farmer’s phone gets a new plan version within seconds. The old version is kept, so every rupee can be traced.' },
    { icon: Truck, title: 'Deliver and get paid', body: 'Buyers confirm, mark delivery with a photo, and record payment. The FPO sees everything on one dashboard.' },
  ]
  return (
    <Page eyebrow="How it works" title="From a failed sale to a rescue plan."
      intro="Harvest Rescue connects a farmer whose sale fell through with nearby buyers who need produce today, and does the money math for them.">
      <div className="grid gap-6 sm:grid-cols-2">
        {steps.map((s, i) => (
          <Reveal key={s.title} delay={i * 0.05}>
            <div className="h-full rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
              <div className="flex items-center gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-xl bg-leaf-100 text-leaf-700"><s.icon size={20} /></span>
                <span className="text-sm font-semibold text-stone-400">Step {i + 1}</span>
              </div>
              <h3 className="mt-4 text-lg font-bold text-soil-900">{s.title}</h3>
              <p className="mt-2 text-sm text-stone-600">{s.body}</p>
            </div>
          </Reveal>
        ))}
      </div>
      <Section title="What the app never does">
        <p>It never invents a buyer, a price, a truck or spare capacity. Every number in a plan comes from a stored offer, a stored mandi price or the FPO’s own cost settings, and the plan keeps a snapshot of all of them.</p>
      </Section>
      <div className="flex flex-wrap gap-3">
        <Link to="/demo" className="rounded-xl bg-soil-900 px-5 py-3 font-semibold text-white">Try the demo</Link>
        <Link to="/fpos" className="rounded-xl border border-stone-300 px-5 py-3 font-semibold text-soil-900">For FPOs</Link>
      </div>
    </Page>
  )
}

export function ForFposPage() {
  const items = [
    { icon: LayoutDashboard, title: 'One live board', body: 'Every open case, its spoilage clock, the active plan and each delivery, updated in real time.' },
    { icon: Users, title: 'Your buyer network', body: 'Verify or suspend buyers, see their offers and how reliably they receive.' },
    { icon: MapPin, title: 'Your costs, your mandi', body: 'Set handling, transport, truck size and which mandi is the baseline. Plans use your numbers.' },
    { icon: CheckCircle2, title: 'Reports you can check', body: 'Download a CSV of every case and plan version, with the inputs behind each figure.' },
  ]
  return (
    <Page eyebrow="For FPOs" title="Rescue more of your members’ harvest."
      intro="Farmer Producer Organisations run Harvest Rescue for their members: farmers report from their phones, your team watches and steps in from the dashboard.">
      <div className="grid gap-6 sm:grid-cols-2">
        {items.map((s) => (
          <div key={s.title} className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
            <s.icon className="text-leaf-700" />
            <h3 className="mt-3 text-lg font-bold text-soil-900">{s.title}</h3>
            <p className="mt-2 text-sm text-stone-600">{s.body}</p>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-3">
        <Link to="/login" className="rounded-xl bg-soil-900 px-5 py-3 font-semibold text-white">FPO sign in</Link>
        <Link to="/contact" className="rounded-xl border border-stone-300 px-5 py-3 font-semibold text-soil-900">Talk to us</Link>
      </div>
    </Page>
  )
}

export function ImpactPage() {
  const [state, setState] = useState({ loading: apiEnabled, data: null, error: null })
  useEffect(() => {
    if (!apiEnabled) return
    let alive = true
    api('/api/v1/public/impact', { auth: false })
      .then((data) => alive && setState({ loading: false, data, error: null }))
      .catch((e) => alive && setState({ loading: false, data: null, error: e instanceof ApiError && e.status === 0 ? 'You are offline.' : 'Could not load the numbers.' }))
    return () => { alive = false }
  }, [])
  const d = state.data
  const tiles = d ? [
    { label: 'Lots rescued', value: d.casesRescued.toLocaleString('en-IN') },
    { label: 'Produce saved', value: `${Math.round(d.kgSaved).toLocaleString('en-IN')} kg` },
    { label: 'Paid to farmers', value: fmtINR(d.rupeesRecovered) },
    { label: 'More than the mandi', value: fmtINR(d.extraOverMandi) },
  ] : []
  return (
    <Page eyebrow="Impact" title="Live numbers, from real rescues only."
      intro="These counters come straight from the database and leave out every demo record.">
      {!apiEnabled && (
        <div className="rounded-2xl border border-sun-300 bg-amber-50 p-5 text-soil-900">
          This site is the public demo, so it is not connected to the live platform yet. The numbers appear here once it is. Nothing is estimated in the meantime.
        </div>
      )}
      {state.loading && <div className="grid gap-4 sm:grid-cols-4" aria-busy="true">{[0, 1, 2, 3].map((i) => <div key={i} className="h-28 animate-pulse rounded-3xl bg-stone-200" />)}</div>}
      {state.error && <div role="alert" className="rounded-2xl border border-tomato-200 bg-tomato-50 p-5 text-tomato-800">{state.error}</div>}
      {d && d.casesRescued === 0 && <div className="rounded-2xl border border-stone-200 bg-white p-5">No lots have been rescued yet.</div>}
      {d && d.casesRescued > 0 && (
        <div className="grid gap-4 sm:grid-cols-4">
          {tiles.map((t) => (
            <div key={t.label} className="rounded-3xl border border-stone-200 bg-white p-5 shadow-sm">
              <div className="text-2xl font-extrabold text-soil-900">{t.value}</div>
              <div className="mt-1 text-sm text-stone-500">{t.label}</div>
            </div>
          ))}
        </div>
      )}
    </Page>
  )
}

export function AboutPage() {
  return (
    <Page eyebrow="About" title="Why we built Harvest Rescue."
      intro="When a buyer cancels or prices crash on harvest day, a farmer has hours, not days, to sell a perishable crop. Too often the only option is to dump it at the nearest mandi for almost nothing.">
      <Section title="What we do">
        <p>We match those lots with hotels, kitchens, retailers and processors nearby who need produce, and we show the farmer exactly what each option pays after transport and handling.</p>
      </Section>
      <Section title="How we work">
        <p>We work through Farmer Producer Organisations, in Telugu first, and we design for basic Android phones and patchy networks.</p>
        <p>Mandi prices come from AGMARKNET (data.gov.in). Distances come from OpenStreetMap road data where available.</p>
      </Section>
    </Page>
  )
}

export function ContactPage() {
  return (
    <Page eyebrow="Contact" title="Get in touch." intro="FPOs, buyers and partners: tell us where you work and what you grow or buy.">
      <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-3 text-soil-900"><Mail className="text-leaf-700" /> <span className="font-semibold">Email the team through the FPO that onboarded you, or open an issue on the project’s GitHub.</span></div>
        <p className="mt-3 text-sm text-stone-500">We do not ask for phone numbers or documents over email. Sign-in always happens with a one-time code sent by SMS.</p>
      </div>
    </Page>
  )
}

export function PrivacyPage() {
  return (
    <Page eyebrow="Privacy" title="Privacy policy" intro="Plain-language summary of what we collect and why.">
      <Section title="What we collect">
        <p>Your phone number (to sign in), your name, village and farm location, your crops, and the reports you send: voice notes, photos and their transcripts.</p>
        <p>For buyers: business details, location, offers, deliveries and payments.</p>
      </Section>
      <Section title="How we use it">
        <p>Only to find buyers for a lot, plan deliveries, pay farmers and keep an audit trail of every plan. Buyers see a farmer’s village and lot, not their phone number. UPI IDs are masked in the app.</p>
      </Section>
      <Section title="Where it is kept">
        <p>Data is stored in MongoDB Atlas. Voice notes and photos are stored privately and are only shown through links that expire in minutes.</p>
      </Section>
      <Section title="Your choices">
        <p>You can ask your FPO to correct or delete your account. Notifications can be turned off in your phone’s settings.</p>
      </Section>
    </Page>
  )
}

export function TermsPage() {
  return (
    <Page eyebrow="Terms" title="Terms of use">
      <Section title="The service">
        <p>Harvest Rescue suggests sale plans using offers that buyers enter and prices published by AGMARKNET. A plan is a recommendation; the sale happens only when the farmer accepts and the buyer confirms.</p>
      </Section>
      <Section title="Buyers">
        <p>Buyers must keep their offers, capacity and receiving hours accurate, and must record cancellations with a reason. FPOs can suspend buyers who repeatedly cancel.</p>
      </Section>
      <Section title="Prices and payments">
        <p>Prices shown are the buyer’s own offer. Payment terms are between the buyer and the farmer or FPO; the app records them.</p>
      </Section>
    </Page>
  )
}

export function NotFoundPage() {
  return (
    <div className="mx-auto flex min-h-[70vh] max-w-xl flex-col items-center justify-center px-6 pt-24 text-center">
      <Tomato size={96} />
      <h1 className="mt-6 text-4xl font-extrabold text-soil-900">This page rolled away.</h1>
      <p className="mt-3 text-stone-600">The link may be old or mistyped.</p>
      <Link to="/" className="mt-8 rounded-xl bg-soil-900 px-5 py-3 font-semibold text-white">Back to home</Link>
    </div>
  )
}
