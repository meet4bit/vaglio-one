import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { browserSessionPersistence, setPersistence } from 'firebase/auth'
import { auth } from '../lib/firebase'
import i18n from '../lib/i18n'
import { AuthProvider } from '../lib/auth'
import { setPanelPasswordReset } from '../lib/mfa'
import AdminApp from './AdminApp'
import '../styles/tokens.css'
import '../styles/app.css'

// Panel jest po polsku; ekrany logowania i onboardingu pochodzą z aplikacji (react-i18next)
i18n.changeLanguage('pl')
// Sesja panelu kończy się razem z kartą przeglądarki: nie zostaje na dysku po zamknięciu
setPersistence(auth, browserSessionPersistence).catch(() => undefined)
setPanelPasswordReset()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <AdminApp />
    </AuthProvider>
  </StrictMode>,
)
