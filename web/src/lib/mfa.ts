/**
 * Logowanie z drugim składnikiem (TOTP) i pierwsze ustawienie konta w aplikacji produkcyjnej (Firebase Identity
 * Platform). SDK ładowany leniwie (lib/auth.tsx), więc ekrany bez logowania go nie pobierają.
 *
 * Przebieg zaproszenia: link z e-maila (oobCode) → nowe hasło → logowanie → dodanie TOTP → ponowne logowanie
 * kodem z aplikacji, żeby token miał drugi składnik, którego wymaga API (app/deps.py: mfa_required).
 */
import type { MultiFactorResolver, TotpSecret, User } from 'firebase/auth'
import { loadFirebase } from './auth'

export const ISSUER = 'VAGLIO'

/** Kod błędu Firebase (auth/...) albo null. */
export function fbCode(err: unknown): string | null {
  const code = (err as { code?: unknown })?.code
  return typeof code === 'string' ? code : null
}

/** Logowanie hasłem. Gdy konto ma TOTP, zwraca resolver do drugiego kroku zamiast zalogować. */
export async function passwordSignIn(email: string, password: string): Promise<MultiFactorResolver | null> {
  const [{ auth }, fa] = await loadFirebase()
  try {
    await fa.signInWithEmailAndPassword(auth, email, password)
    return null
  } catch (err) {
    if (fbCode(err) === 'auth/multi-factor-auth-required') return fa.getMultiFactorResolver(auth, err as never)
    throw err
  }
}

export async function resolveTotp(resolver: MultiFactorResolver, code: string): Promise<void> {
  const [, fa] = await loadFirebase()
  const hint = resolver.hints.find((h) => h.factorId === fa.TotpMultiFactorGenerator.FACTOR_ID) ?? resolver.hints[0]
  await resolver.resolveSignIn(fa.TotpMultiFactorGenerator.assertionForSignIn(hint.uid, code.replace(/\s/g, '')))
}

export async function currentUser(): Promise<User | null> {
  const [{ auth }] = await loadFirebase()
  return auth.currentUser
}

export async function startTotp(user: User): Promise<{ secret: TotpSecret; uri: string; key: string }> {
  const [, fa] = await loadFirebase()
  const session = await fa.multiFactor(user).getSession()
  const secret = await fa.TotpMultiFactorGenerator.generateSecret(session)
  return { secret, uri: secret.generateQrCodeUrl(user.email ?? undefined, ISSUER), key: secret.secretKey }
}

export async function finishTotp(user: User, secret: TotpSecret, code: string, label: string): Promise<void> {
  const [, fa] = await loadFirebase()
  await fa.multiFactor(user).enroll(fa.TotpMultiFactorGenerator.assertionForEnrollment(secret, code.replace(/\s/g, '')), label)
}

export async function hasTotp(user: User): Promise<boolean> {
  const [, fa] = await loadFirebase()
  return fa.multiFactor(user).enrolledFactors.some((f) => f.factorId === fa.TotpMultiFactorGenerator.FACTOR_ID)
}

/** Adres konta z kodu z linku. Rzuca auth/expired-action-code albo auth/invalid-action-code. */
export async function emailForCode(code: string): Promise<string> {
  const [{ auth }, fa] = await loadFirebase()
  return fa.verifyPasswordResetCode(auth, code)
}

export async function setPassword(code: string, password: string): Promise<void> {
  const [{ auth }, fa] = await loadFirebase()
  await fa.confirmPasswordReset(auth, code, password)
}

export async function signOutAll(): Promise<void> {
  const [{ auth }, fa] = await loadFirebase()
  await fa.signOut(auth)
}

// Panel zespołu ma własny reset: link idzie na adres z sesji Cloudflare Access (api/app/platform_api.py)
let passwordResetUrl = '/api/public/password-reset'
export function setPanelPasswordReset() { passwordResetUrl = '/api/platform/auth/password-reset' }

export async function requestPasswordLink(email: string, lang: string): Promise<void> {
  // Odpowiedź jest zawsze ta sama (api/app/routers/public.py), więc nie pokazujemy, czy konto istnieje
  await fetch(passwordResetUrl, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Vaglio-Admin': '1' }, body: JSON.stringify({ email, lang }),
  })
}

/** Minimalne wymagania hasła: długość jak w polityce Firebase projektu (min. 12 znaków). */
export const MIN_PASSWORD = 12
