/**
 * Stan logowania: Firebase Auth (lokalnie emulator). SDK ładowany leniwie, dopiero gdy jest potrzebny.
 */
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

export type AuthUser = { uid: string }

type AuthState = {
  user: AuthUser | null
  ready: boolean
  signIn: (email: string, password?: string) => Promise<void>
  signOut: () => Promise<void>
}

const Ctx = createContext<AuthState | null>(null)

export const SIGNED_IN_HINT = 'vaglio.signedIn'

/** Czy przy ostatniej wizycie ktoś był zalogowany (Firebase odpowiada asynchronicznie, a ta wartość od razu). */
export function signedInHint(): boolean {
  try {
    return localStorage.getItem(SIGNED_IN_HINT) === '1'
  } catch {
    return false
  }
}

export const loadFirebase = () => Promise.all([import('./firebase'), import('firebase/auth')])

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    let unsubscribe: (() => void) | undefined
    let cancelled = false
    loadFirebase().then(([{ auth }, fa]) => {
      if (cancelled) return
      unsubscribe = fa.onIdTokenChanged(auth, (u) => {
        setUser(u ? { uid: u.uid } : null)
        setReady(true)
        // Podpowiedź dla pierwszego renderu (App): czy pokazać od razu stronę publiczną z prerenderu
        try {
          if (u) localStorage.setItem(SIGNED_IN_HINT, '1')
          else localStorage.removeItem(SIGNED_IN_HINT)
        } catch { /* tryb prywatny: bez podpowiedzi */ }
      })
    })
    return () => {
      cancelled = true
      unsubscribe?.()
    }
  }, [])

  const value: AuthState = {
    user,
    ready,
    signIn: async (email, password) => {
      const [{ auth }, fa] = await loadFirebase()
      await fa.signInWithEmailAndPassword(auth, email, password ?? '')
    },
    signOut: async () => {
      const [{ auth }, fa] = await loadFirebase()
      await fa.signOut(auth)
    },
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth poza AuthProvider')
  return v
}

export async function idToken(): Promise<string | null> {
  const [{ auth }] = await loadFirebase()
  return auth.currentUser ? auth.currentUser.getIdToken() : null
}
