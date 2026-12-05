import { initializeApp } from 'firebase/app'
import { connectAuthEmulator, getAuth } from 'firebase/auth'

const projectId = import.meta.env.VITE_FIREBASE_PROJECT_ID || 'demo-vaglio'

// Projekt "demo-*" działa wyłącznie z emulatorem: klucz API nie jest prawdziwy i nic nie trafia do Google.
// W produkcji konfiguracja z aplikacji webowej w projekcie Firebase (zmienne VITE_FIREBASE_* przy buildzie).
const app = initializeApp({
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || 'demo-key',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || `${projectId}.firebaseapp.com`,
  projectId,
  appId: import.meta.env.VITE_FIREBASE_APP_ID || undefined,
})

export const auth = getAuth(app)

const emulator = import.meta.env.VITE_FIREBASE_AUTH_EMULATOR
if (emulator) {
  connectAuthEmulator(auth, emulator, { disableWarnings: true })
}

