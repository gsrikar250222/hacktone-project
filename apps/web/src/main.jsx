import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import App from './App'
import { LangProvider } from './lib/lang'
import { AuthProvider } from './lib/auth'
import './index.css'

// HashRouter so deep links work on any static host (Hostinger, Vercel, Netlify) even without a rewrite rule
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <HashRouter>
      <AuthProvider>
        <LangProvider>
          <App />
        </LangProvider>
      </AuthProvider>
    </HashRouter>
  </StrictMode>,
)
