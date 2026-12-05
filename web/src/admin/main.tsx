import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from '../lib/i18n'
import { AuthProvider } from '../lib/auth'
import { setPanelPasswordReset } from '../lib/mfa'
import AdminApp from './AdminApp'
import '../styles/tokens.css'
import '../styles/app.css'

// Panel jest po polsku; ekrany logowania i onboardingu pochodzą z aplikacji (react-i18next)
i18n.changeLanguage('pl')
setPanelPasswordReset()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <AdminApp />
    </AuthProvider>
  </StrictMode>,
)
