/**
 * Kod z aplikacji uwierzytelniającej (6 cyfr) i dodanie TOTP do konta: kod QR, klucz do przepisania, weryfikacja.
 */
import type { TotpSecret, User } from 'firebase/auth'
import QRCode from 'qrcode'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { fbCode, finishTotp, startTotp } from '../lib/mfa'

export function TotpCodeForm({ onSubmit, submitLabel, busy, error }: {
  onSubmit: (code: string) => void; submitLabel: string; busy: boolean; error: string | null
}) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const submit = (e: FormEvent) => { e.preventDefault(); onSubmit(code) }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="field">
        <label htmlFor="totp">{t('mfa.code')}</label>
        <input id="totp" className="mono totp-input" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}"
          maxLength={7} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus />
        <small className="muted">{t('mfa.codeHint')}</small>
      </div>
      {error && <div className="notice fail" role="alert">{error}</div>}
      <button className="btn" type="submit" disabled={busy}>{submitLabel}</button>
    </form>
  )
}

export function mfaError(t: (k: string) => string, err: unknown): string {
  const code = fbCode(err)
  if (code === 'auth/invalid-verification-code' || code === 'auth/totp-challenge-timeout') return t('mfa.badCode')
  if (code === 'auth/requires-recent-login') return t('mfa.recentLogin')
  if (code === 'auth/too-many-requests') return t('auth.tooMany')
  return t('errors.generic')
}

export function TotpEnroll({ user, onDone }: { user: User; onDone: () => void }) {
  const { t } = useTranslation()
  const [secret, setSecret] = useState<{ secret: TotpSecret; key: string; qr: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    startTotp(user)
      .then(async ({ secret, uri, key }) => {
        const qr = await QRCode.toDataURL(uri, { margin: 1, width: 220, errorCorrectionLevel: 'M' })
        if (!cancelled) setSecret({ secret, key, qr })
      })
      .catch((err) => !cancelled && setError(mfaError(t, err)))
    return () => { cancelled = true }
  }, [user, t])

  const verify = async (code: string) => {
    if (!secret) return
    setBusy(true)
    setError(null)
    try {
      await finishTotp(user, secret.secret, code, t('mfa.factorLabel'))
      onDone()
    } catch (err) {
      setError(mfaError(t, err))
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <ol className="mfa-steps">
        <li>{t('mfa.step1')}</li>
        <li>{t('mfa.step2')}</li>
        <li>{t('mfa.step3')}</li>
      </ol>
      {secret ? (
        <div className="mfa-qr">
          <img src={secret.qr} width={220} height={220} alt={t('mfa.qrAlt')} />
          <div className="small">
            <div className="muted">{t('mfa.keyLabel')}</div>
            <code className="mono mfa-key">{secret.key.replace(/(.{4})/g, '$1 ').trim()}</code>
          </div>
        </div>
      ) : !error && <p className="muted small">{t('common.loading')}</p>}
      <TotpCodeForm onSubmit={verify} submitLabel={t('mfa.enable')} busy={busy || !secret} error={error} />
    </div>
  )
}
