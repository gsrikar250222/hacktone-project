import { useEffect } from 'react'
import { Route, Routes, useLocation } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Footer, Navbar } from './components/ui'
import { Splash, ScrollVine } from './components/farm'
import Landing from './pages/Landing'
import FarmerPage from './pages/FarmerApp'
import BuyerPage from './pages/BuyerApp'
import Dashboard from './pages/Dashboard'
import Demo from './pages/Demo'
import Login from './pages/Login'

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
        <Routes location={location}>
          <Route path="/" element={<Landing />} />
          <Route path="/demo" element={<Demo />} />
          <Route path="/farmer" element={<FarmerPage />} />
          <Route path="/buyer" element={<BuyerPage />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/login" element={<Login />} />
          <Route path="*" element={<Landing />} />
        </Routes>
      </motion.main>
    </AnimatePresence>
  )
}
