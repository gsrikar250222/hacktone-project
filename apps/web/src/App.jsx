import { Suspense, lazy, useEffect } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Footer, Navbar } from './components/ui'
import { Splash, ScrollVine } from './components/farm'
import Landing from './pages/Landing'
import { useAuth } from './lib/auth'
import { homeFor } from './lib/roles'

// Landing ships in the main bundle; every other page loads on demand.
const FarmerPage = lazy(() => import('./pages/FarmerHome'))
const BuyerPage = lazy(() => import('./pages/BuyerHome'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Login = lazy(() => import('./pages/Login'))
const ToolsPage = lazy(() => import('./pages/Tools'))
const info = (name) => lazy(() => import('./pages/Info').then((m) => ({ default: m[name] })))
const HowItWorksPage = info('HowItWorksPage')
const ForFposPage = info('ForFposPage')
const ImpactPage = info('ImpactPage')
const AboutPage = info('AboutPage')
const ContactPage = info('ContactPage')
const PrivacyPage = info('PrivacyPage')
const TermsPage = info('TermsPage')
const NotFoundPage = info('NotFoundPage')
const fpo = (name) => lazy(() => import('./pages/Fpo').then((m) => ({ default: m[name] })))
const FpoCasePage = fpo('FpoCasePage')
const FpoBuyersPage = fpo('FpoBuyersPage')
const FpoAnalyticsPage = fpo('FpoAnalyticsPage')
const FpoSettingsPage = fpo('FpoSettingsPage')
const ops = (name) => lazy(() => import('./pages/FpoOps').then((m) => ({ default: m[name] })))
const trust = (name) => lazy(() => import('./pages/Trust').then((m) => ({ default: m[name] })))
const LotPublicPage = trust('LotPublicPage')
const TransporterPage = lazy(() => import('./pages/Transporter'))
const MapExplorer = lazy(() => import('./pages/MapExplorer'))
const AdminPage = lazy(() => import('./pages/Admin').then((m) => ({ default: m.AdminPage })))
const ReceiptPage = trust('ReceiptPage')
const FpoOpsPage = ops('FpoOpsPage')
const FpoDisputesPage = ops('FpoDisputesPage')
const FpoMoneyPage = ops('FpoMoneyPage')
const FpoQuotesPage = ops('FpoQuotesPage')
const FpoFarmersPage = ops('FpoFarmersPage')
const insights = (name) => lazy(() => import('./pages/FpoInsights').then((m) => ({ default: m[name] })))
const FpoFinancePage = insights('FpoFinancePage')
const FpoHarvestPage = insights('FpoHarvestPage')
const FpoPerformancePage = insights('FpoPerformancePage')
const FpoAnomaliesPage = insights('FpoAnomaliesPage')

function PageLoading() {
  return <div className="flex min-h-[60vh] items-center justify-center pt-24" role="status" aria-live="polite">
    <span className="h-10 w-10 animate-spin rounded-full border-4 border-leaf-200 border-t-leaf-600" />
    <span className="sr-only">Loading</span>
  </div>
}

/** /app sends a signed-in person to their own dashboard (and everyone else to sign in). */
function MyDashboard() {
  const { user, ready } = useAuth()
  if (!ready) return <PageLoading />
  return <Navigate to={homeFor(user)} replace />
}

function ScrollTop() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return null
}

export default function App() {
  return (
    <>
      <ScrollTop />
      <Splash />
      <ScrollVine />
      <Navbar />
      <AnimatedRoutes />
      <Footer />
    </>
  )
}

function AnimatedRoutes() {
  const location = useLocation()
  return (
    <AnimatePresence mode="wait">
      <motion.main key={location.pathname}
        initial={{ opacity: 0, y: 24, filter: 'blur(6px)' }} animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
        exit={{ opacity: 0, y: -16, filter: 'blur(6px)' }} transition={{ duration: 0.35, ease: 'easeOut' }}>
        <Suspense fallback={<PageLoading />}>
        <Routes location={location}>
          <Route path="/" element={<Landing />} />
          <Route path="/app" element={<MyDashboard />} />
          <Route path="/demo" element={<Navigate to="/" replace />} />
          <Route path="/farmer" element={<FarmerPage />} />
          <Route path="/buyer" element={<BuyerPage />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/login" element={<Login />} />
          <Route path="/fpo/cases/:id" element={<FpoCasePage />} />
          <Route path="/fpo/buyers" element={<FpoBuyersPage />} />
          <Route path="/fpo/analytics" element={<FpoAnalyticsPage />} />
          <Route path="/fpo/settings" element={<FpoSettingsPage />} />
          <Route path="/fpo/ops" element={<FpoOpsPage />} />
          <Route path="/fpo/disputes" element={<FpoDisputesPage />} />
          <Route path="/fpo/money" element={<FpoMoneyPage />} />
          <Route path="/fpo/quotes" element={<FpoQuotesPage />} />
          <Route path="/fpo/farmers" element={<FpoFarmersPage />} />
          <Route path="/fpo/finance" element={<FpoFinancePage />} />
          <Route path="/fpo/harvests" element={<FpoHarvestPage />} />
          <Route path="/fpo/performance" element={<FpoPerformancePage />} />
          <Route path="/fpo/alerts" element={<FpoAnomaliesPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="/transporter" element={<TransporterPage />} />
          <Route path="/map" element={<MapExplorer />} />
          <Route path="/lot/:caseNo" element={<LotPublicPage />} />
          <Route path="/receipt/:id" element={<ReceiptPage />} />
          <Route path="/tools" element={<ToolsPage />} />
          <Route path="/how-it-works" element={<HowItWorksPage />} />
          <Route path="/fpos" element={<ForFposPage />} />
          <Route path="/impact" element={<ImpactPage />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
        </Suspense>
      </motion.main>
    </AnimatePresence>
  )
}
