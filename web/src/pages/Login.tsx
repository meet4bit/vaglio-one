import type { MultiFactorResolver } from 'firebase/auth'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { TotpCodeForm, mfaError } from '../components/Totp'
import { LANGUAGES } from '../lib/i18n'
import { fbCode, passwordSignIn, requestPasswordLink, resolveTotp } from '../lib/mfa'
import { SITE_URL } from '../lib/site'

/** panel: logowanie do panelu zespołu, bez odnośnika do strony produktu. */
export default function Login({ panel = false }: { panel?: boolean }) {
  const { t, i18n } = useTranslation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Drugi krok logowania (konto z TOTP) i prośba o link do ustawienia hasła
  const [resolver, setResolver] = useState<MultiFactorResolver | null>(null)
  const [mode, setMode] = useState<'signin' | 'forgot' | 'sent'>('signin')

  const go = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await passwordSignIn(email, password)
      if (r) setResolver(r)
    } catch (err) {
      setError(fbCode(err) === 'auth/too-many-requests' ? t('auth.tooMany') : t('auth.failed'))
    } finally {
      setBusy(false)
    }
  }

  const second = async (code: string) => {
    if (!resolver) return
    setBusy(true)
    setError(null)
    try {
      await resolveTotp(resolver, code)
    } catch (err) {
      setError(mfaError(t, err))
      setBusy(false)
    }
  }

  const forgot = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      await requestPasswordLink(email, i18n.resolvedLanguage ?? 'pl')
      setMode('sent')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <div className="card login-card">
        <div className="stack">
          <div className="row between">
            <span className="brand-name" style={{ color: 'var(--color-primary)' }}>VAGLIO</span>
            <div className="row small">
              {LANGUAGES.map((l) => (
                <button key={l.code} className="btn ghost small" aria-pressed={i18n.resolvedLanguage === l.code} onClick={() => i18n.changeLanguage(l.code)}>
                  {l.label}
                </button>
              ))}
            </div>
          </div>
          <h1>{resolver ? t('auth.totpTitle') : mode === 'signin' ? t(panel ? 'auth.panelTitle' : 'auth.title') : t('auth.forgotTitle')}</h1>
          {resolver ? (
            <>
              <p className="muted">{t('auth.totpLead')}</p>
              <TotpCodeForm onSubmit={second} submitLabel={t('auth.signIn')} busy={busy} error={error} />
              <button className="btn ghost small" onClick={() => { setResolver(null); setError(null) }}>{t('auth.otherAccount')}</button>
            </>
          ) : mode === 'forgot' ? (
            <form className="stack" onSubmit={forgot}>
              <p className="muted">{t(panel ? 'auth.panelForgotLead' : 'auth.forgotLead')}</p>
              <div className="field">
                <label htmlFor="email">{t('auth.email')}</label>
                <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <button className="btn" type="submit" disabled={busy}>{t('auth.sendLink')}</button>
              <button type="button" className="btn ghost small" onClick={() => setMode('signin')}>{t('auth.backToSignIn')}</button>
            </form>
          ) : mode === 'sent' ? (
            <>
              <div className="notice pass" role="status">{t('auth.linkSent')}</div>
              <button className="btn ghost small" onClick={() => setMode('signin')}>{t('auth.backToSignIn')}</button>
            </>
          ) : (
          <>
          <p className="muted">{t(panel ? 'auth.panelLead' : 'auth.lead')}</p>
          <form className="stack" onSubmit={go}>
            <div className="field">
              <label htmlFor="email">{t('auth.email')}</label>
              <input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div className="field">
              <label htmlFor="password">{t('auth.password')}</label>
              <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            {error && <div className="notice fail" role="alert">{error}</div>}
            <button className="btn" type="submit" disabled={busy}>{t('auth.signIn')}</button>
          </form>
          <button type="button" className="btn ghost small" style={{ alignSelf: 'flex-start' }} onClick={() => { setMode('forgot'); setError(null) }}>{t('auth.forgot')}</button>
          </>
          )}
          {!panel && SITE_URL && <a className="small" href={SITE_URL}>{t('auth.backToSite')}</a>}
        </div>
        <div className="login-side">
          <h1 style={{ fontSize: '1.2rem' }}>{panel ? t('auth.panelTitle') : t('auth.accessTitle')}</h1>
          <p className="small">{t(panel ? 'auth.panelSide' : 'auth.inviteOnly')}</p>
        </div>
      </div>
    </div>
  )
}
