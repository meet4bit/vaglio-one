/**
 * /onboarding#mode=invite|reset&oobCode=…&lang=…  Link z zaproszenia albo z resetu hasła (api/app/accounts.py).
 *
 * 1. Kod z linku → adres konta (gdy wygasł: prośba o nowy link).
 * 2. Nowe hasło i logowanie.
 * 3. Konto bez TOTP: dodanie aplikacji uwierzytelniającej, potem ponowne logowanie kodem, żeby token miał drugi
 *    składnik wymagany przez API. Konto z TOTP (reset hasła): od razu kod z aplikacji.
 * Dalej aplikacja: administrator nowej organizacji potwierdza jej dane (pages/OrgSetup.tsx).
 */
import type { MultiFactorResolver, User } from 'firebase/auth'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import { TotpCodeForm, TotpEnroll, mfaError } from '../components/Totp'
import { LANGUAGES } from '../lib/i18n'
import { MIN_PASSWORD, currentUser, emailForCode, fbCode, hasTotp, passwordSignIn, requestPasswordLink, resolveTotp, setPassword, signOutAll } from '../lib/mfa'

type Step = 'checking' | 'invalid' | 'password' | 'totp' | 'enroll' | 'relogin' | 'sent'

export default function Onboarding() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  // Kod z linku czytamy raz i usuwamy z paska adresu (historia przeglądarki, nagłówek Referer)
  // Parametry są we fragmencie adresu (nie trafiają do logów serwera); starsze linki miały je w zapytaniu
  const [params] = useState(() => new URLSearchParams(window.location.hash.length > 1 ? window.location.hash.slice(1) : window.location.search))
  const code = params.get('oobCode') ?? ''
  const mode = params.get('mode') === 'reset' ? 'reset' : 'invite'
  const [step, setStep] = useState<Step>('checking')
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [resolver, setResolver] = useState<MultiFactorResolver | null>(null)
  const [user, setUser] = useState<User | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const lang = params.get('lang')
    if (lang && LANGUAGES.some((l) => l.code === lang)) i18n.changeLanguage(lang)
    window.history.replaceState(null, '', '/onboarding')
    if (!code) { setStep('invalid'); return }
    // Link z innej sesji: wylogowujemy, żeby nie dodać TOTP do cudzego konta, ale dopiero gdy kod jest ważny.
    // Samo wejście na /onboarding (np. z obcego odnośnika) nie kończy bieżącej sesji.
    emailForCode(code)
      .then(async (e) => { await signOutAll().catch(() => undefined); setEmail(e); setStep('password') })
      .catch(() => setStep('invalid'))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try { await fn() } catch (err) { setError(fbCode(err)?.startsWith('auth/') ? authError(err) : t('errors.generic')) } finally { setBusy(false) }
  }
  const authError = (err: unknown) => {
    const c = fbCode(err)
    if (c === 'auth/weak-password' || c === 'auth/password-does-not-meet-requirements') return t('onboarding.weakPassword', { min: MIN_PASSWORD })
    if (c === 'auth/expired-action-code' || c === 'auth/invalid-action-code') return t('onboarding.expired')
    return mfaError(t, err)
  }

  const savePassword = (e: FormEvent) => {
    e.preventDefault()
    if (pw.length < MIN_PASSWORD) { setError(t('onboarding.weakPassword', { min: MIN_PASSWORD })); return }
    if (pw !== pw2) { setError(t('onboarding.mismatch')); return }
    run(async () => {
      await setPassword(code, pw)
      const r = await passwordSignIn(email, pw)
      if (r) { setResolver(r); setStep('totp'); return }
      const u = await currentUser()
      if (u && await hasTotp(u)) { await signOutAll(); setStep('relogin'); return }
      setUser(u)
      setStep('enroll')
    })
  }

  const afterEnroll = () => run(async () => {
    // Token sprzed dodania TOTP nie ma drugiego składnika: logujemy się ponownie, już z kodem
    await signOutAll()
    const r = await passwordSignIn(email, pw)
    if (!r) throw new Error('mfa_not_enrolled')
    setResolver(r)
    setStep('relogin')
  })

  const relogin = async () => {
    const r = await passwordSignIn(email, pw)
    if (r) setResolver(r)
  }
  useEffect(() => { if (step === 'relogin' && !resolver) relogin().catch(() => undefined) }, [step, resolver]) // eslint-disable-line react-hooks/exhaustive-deps

  const finish = (otp: string) => run(async () => {
    if (!resolver) return
    await resolveTotp(resolver, otp)
    navigate('/', { replace: true })
  })

  const sendNewLink = (e: FormEvent) => {
    e.preventDefault()
    run(async () => { await requestPasswordLink(email, i18n.resolvedLanguage ?? 'pl'); setStep('sent') })
  }

  const title = mode === 'reset' ? t('onboarding.resetTitle') : t('onboarding.title')
  const stepNo = { checking: 1, invalid: 1, sent: 1, password: 1, totp: 2, enroll: 2, relogin: 3 }[step]

  return (
    <div className="login">
      <div className="card login-card onboarding-card">
        <div className="stack">
          <div className="row between">
            <span className="brand-name" style={{ color: 'var(--color-primary)' }}>VAGLIO</span>
            <div className="row small">
              {LANGUAGES.map((l) => (
                <button key={l.code} className="btn ghost small" aria-pressed={i18n.resolvedLanguage === l.code} onClick={() => i18n.changeLanguage(l.code)}>{l.label}</button>
              ))}
            </div>
          </div>
          <h1>{title}</h1>
          {email && step !== 'invalid' && step !== 'sent' && <p className="muted">{t('onboarding.account', { email })}</p>}

          {step === 'checking' && <p className="muted">{t('common.loading')}</p>}

          {step === 'invalid' && (
            <form className="stack" onSubmit={sendNewLink}>
              <div className="notice warn" role="status">{t('onboarding.expired')}</div>
              <div className="field">
                <label htmlFor="email">{t('auth.email')}</label>
                <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              {error && <div className="notice fail" role="alert">{error}</div>}
              <button className="btn" type="submit" disabled={busy}>{t('auth.sendLink')}</button>
            </form>
          )}

          {step === 'sent' && <div className="notice pass" role="status">{t('auth.linkSent')}</div>}

          {step === 'password' && (
            <form className="stack" onSubmit={savePassword}>
              <input type="email" autoComplete="username" value={email} readOnly hidden />
              <div className="field">
                <label htmlFor="pw">{t('onboarding.password')}</label>
                <input id="pw" type="password" autoComplete="new-password" minLength={MIN_PASSWORD} value={pw} onChange={(e) => setPw(e.target.value)} required autoFocus />
                <small className="muted">{t('onboarding.passwordHint', { min: MIN_PASSWORD })}</small>
              </div>
              <div className="field">
                <label htmlFor="pw2">{t('onboarding.password2')}</label>
                <input id="pw2" type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} required />
              </div>
              {error && <div className="notice fail" role="alert">{error}</div>}
              <button className="btn" type="submit" disabled={busy}>{t('onboarding.savePassword')}</button>
            </form>
          )}

          {step === 'enroll' && user && (
            <>
              <p>{t('onboarding.enrollLead')}</p>
              <TotpEnroll user={user} onDone={afterEnroll} />
              {error && <div className="notice fail" role="alert">{error}</div>}
            </>
          )}

          {(step === 'totp' || step === 'relogin') && (
            <>
              <p>{step === 'relogin' ? t('onboarding.reloginLead') : t('auth.totpLead')}</p>
              <TotpCodeForm onSubmit={finish} submitLabel={t('auth.signIn')} busy={busy || !resolver} error={error} />
            </>
          )}
        </div>
        <div className="login-side">
          <h2 style={{ fontSize: '1.2rem', color: '#fff', margin: 0 }}>{t('onboarding.sideTitle')}</h2>
          <ol className="onboarding-steps">
            {[1, 2, 3].map((n) => (
              <li key={n} aria-current={n === stepNo ? 'step' : undefined} className={n < stepNo ? 'done' : undefined}>
                <strong>{t(`onboarding.steps.${n}.title`)}</strong>
                <small>{t(`onboarding.steps.${n}.body`)}</small>
              </li>
            ))}
          </ol>
          <p className="small">{t('onboarding.sideNote')}</p>
        </div>
      </div>
    </div>
  )
}
