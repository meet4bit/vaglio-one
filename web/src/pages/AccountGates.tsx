/**
 * Bramki po zalogowaniu w aplikacji produkcyjnej:
 *   MfaSetup  serwer wymaga drugiego składnika, a token go nie ma (np. przerwane pierwsze ustawienie konta)
 *   OrgSetup  administrator nowej organizacji potwierdza jej nazwę i sektor oraz akceptuje Regulamin i Umowę
 *             powierzenia w imieniu organizacji (api/app/routers/onboarding.py, api/app/legal.py)
 *   LegalAccept   organizacja już uruchomiona, nowa wersja dokumentów: akceptuje administrator
 *   LegalWaiting  pozostali użytkownicy czekają na akceptację administratora (wariant A)
 */
import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { User } from 'firebase/auth'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { TotpEnroll } from '../components/Totp'
import { ErrorBox } from '../components/ui'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { currentUser, hasTotp } from '../lib/mfa'
import type { LegalDoc, LegalState, Me } from '../lib/types'

export function MfaSetup() {
  const { t } = useTranslation()
  const { signOut } = useAuth()
  const [user, setUser] = useState<User | null>(null)
  const [enrolled, setEnrolled] = useState<boolean | null>(null)
  useEffect(() => {
    currentUser().then(async (u) => { setUser(u); setEnrolled(u ? await hasTotp(u) : false) })
  }, [])
  return (
    <div className="login">
      <div className="card stack" style={{ maxWidth: 560 }}>
        <span className="brand-name" style={{ color: 'var(--color-primary)' }}>VAGLIO</span>
        <h1>{t('mfa.title')}</h1>
        {enrolled ? (
          // Konto ma już TOTP, ale ta sesja zaczęła się bez kodu: wystarczy zalogować się ponownie
          <p>{t('mfa.reloginNeeded')}</p>
        ) : (
          <>
            <p>{t('mfa.lead')}</p>
            {user && <TotpEnroll user={user} onDone={() => setEnrolled(true)} />}
          </>
        )}
        <button className={enrolled ? 'btn' : 'btn ghost small'} onClick={() => signOut()}>{enrolled ? t('mfa.signInAgain') : t('auth.signOut')}</button>
      </div>
    </div>
  )
}

const SECTORS = ['bank', 'financial', 'other'] as const

/** Dokumenty do akceptacji i wersje, które administrator widział (serwer odrzuci nieaktualną: 409) */
function versionsOf(legal: LegalState | undefined): Partial<Record<LegalDoc, string>> {
  const out: Partial<Record<LegalDoc, string>> = {}
  for (const d of legal?.pending ?? []) { const v = legal?.current[d]?.version; if (v) out[d] = v }
  return out
}

/** Pola akceptacji: domyślnie niezaznaczone, osobno Regulamin i Umowa powierzenia z oświadczeniem o umocowaniu */
function LegalChecks({ me, checked, onChange }: { me: Me; checked: Partial<Record<LegalDoc, boolean>>; onChange: (d: LegalDoc, v: boolean) => void }) {
  const { t, i18n } = useTranslation()
  const en = (i18n.resolvedLanguage ?? 'pl') === 'en'
  const pending = me.legal?.pending ?? []
  if (pending.length === 0) return null
  return (
    <fieldset className="field">
      <legend>{t('legal.legend')}</legend>
      {pending.map((d) => {
        const doc = me.legal?.current[d]
        if (!doc) return null
        return (
          <label key={d} className="row" style={{ gap: 8, alignItems: 'flex-start' }}>
            <input type="checkbox" checked={!!checked[d]} onChange={(e) => onChange(d, e.target.checked)} />
            <span>
              {t(`legal.accept.${d}`, { org: me.tenant.name, version: doc.version })}{' '}
              <a href={en ? doc.url_en : doc.url_pl} target="_blank" rel="noopener noreferrer">{t('legal.open')}</a>
            </span>
          </label>
        )
      })}
    </fieldset>
  )
}

function useLegalChecks(me: Me) {
  const [checked, setChecked] = useState<Partial<Record<LegalDoc, boolean>>>({})
  const allChecked = (me.legal?.pending ?? []).every((d) => checked[d])
  return { checked, allChecked, onChange: (d: LegalDoc, v: boolean) => setChecked((c) => ({ ...c, [d]: v })) }
}

/** Strefy IANA znane przeglądarce (serwer sprawdza je w bazie stref PostgreSQL); bieżąca zawsze na liście */
function timeZones(current: string): string[] {
  let zones: string[] = []
  try { zones = Intl.supportedValuesOf('timeZone') } catch { /* starsza przeglądarka: tylko bieżąca i UTC */ }
  return Array.from(new Set([current, 'UTC', ...zones])).sort((a, b) => a.localeCompare(b))
}

export function OrgSetup({ me }: { me: Me }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const [name, setName] = useState(me.tenant.name)
  const [sector, setSector] = useState<string>(me.tenant.sector)
  const [timeZone, setTimeZone] = useState<string>(me.tenant.time_zone || 'Europe/Warsaw')
  const legal = useLegalChecks(me)
  const save = useMutation({
    mutationFn: () => api.patch('/v1/onboarding/organization', {
      name, sector, time_zone: timeZone, accept: versionsOf(me.legal), locale: i18n.resolvedLanguage ?? 'pl',
    }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['me'] }),
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (legal.allChecked) save.mutate() }
  return (
    <div className="login">
      <form className="card stack" style={{ maxWidth: 560 }} onSubmit={submit}>
        <span className="brand-name" style={{ color: 'var(--color-primary)' }}>VAGLIO</span>
        <h1>{t('orgSetup.title')}</h1>
        <p className="muted">{t('orgSetup.lead')}</p>
        <div className="field">
          <label htmlFor="org-name">{t('orgSetup.name')}</label>
          <input id="org-name" value={name} minLength={2} maxLength={200} onChange={(e) => setName(e.target.value)} required />
        </div>
        <fieldset className="field">
          <legend>{t('orgSetup.sector')}</legend>
          {SECTORS.map((s) => (
            <label key={s} className="row" style={{ gap: 8, alignItems: 'flex-start' }}>
              <input type="radio" name="sector" value={s} checked={sector === s} onChange={() => setSector(s)} />
              <span><strong>{t(`orgSetup.sectors.${s}.label`)}</strong><br /><small className="muted">{t(`orgSetup.sectors.${s}.hint`)}</small></span>
            </label>
          ))}
        </fieldset>
        <div className="field">
          <label htmlFor="org-tz">{t('orgSetup.timeZone')}</label>
          <select id="org-tz" value={timeZone} onChange={(e) => setTimeZone(e.target.value)} aria-describedby="org-tz-hint">
            {timeZones(timeZone).map((z) => <option key={z} value={z}>{z.replaceAll('_', ' ')}</option>)}
          </select>
          <small id="org-tz-hint" className="muted">{t('orgSetup.timeZoneHint')}</small>
        </div>
        <LegalChecks me={me} checked={legal.checked} onChange={legal.onChange} />
        {save.error && <ErrorBox error={save.error} />}
        <button className="btn" type="submit" disabled={save.isPending || !legal.allChecked}>{t('orgSetup.save')}</button>
        <p className="muted small">{t('orgSetup.next')}</p>
      </form>
    </div>
  )
}

export function LegalAccept({ me }: { me: Me }) {
  const { t, i18n } = useTranslation()
  const { signOut } = useAuth()
  const qc = useQueryClient()
  const legal = useLegalChecks(me)
  const save = useMutation({
    mutationFn: () => api.post('/v1/onboarding/legal', { ...versionsOf(me.legal), locale: i18n.resolvedLanguage ?? 'pl' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['me'] }),
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (legal.allChecked) save.mutate() }
  return (
    <div className="login">
      <form className="card stack" style={{ maxWidth: 560 }} onSubmit={submit}>
        <span className="brand-name" style={{ color: 'var(--color-primary)' }}>VAGLIO</span>
        <h1>{t('legal.title')}</h1>
        <p className="muted">{t('legal.lead', { org: me.tenant.name })}</p>
        <LegalChecks me={me} checked={legal.checked} onChange={legal.onChange} />
        {save.error && <ErrorBox error={save.error} />}
        <button className="btn" type="submit" disabled={save.isPending || !legal.allChecked}>{t('legal.save')}</button>
        <p className="muted small">{t('legal.individual')}</p>
        <button type="button" className="btn ghost small" onClick={() => signOut()}>{t('auth.signOut')}</button>
      </form>
    </div>
  )
}

export function LegalWaiting({ me }: { me: Me }) {
  const { t } = useTranslation()
  const { signOut } = useAuth()
  const qc = useQueryClient()
  return (
    <div className="login">
      <div className="card stack" style={{ maxWidth: 560 }} role="status">
        <span className="brand-name" style={{ color: 'var(--color-primary)' }}>VAGLIO</span>
        <h1>{t('legal.waitingTitle')}</h1>
        <p>{t('legal.waitingLead', { org: me.tenant.name })}</p>
        <button className="btn" onClick={() => qc.invalidateQueries({ queryKey: ['me'] })}>{t('legal.check')}</button>
        <button className="btn ghost small" onClick={() => signOut()}>{t('auth.signOut')}</button>
      </div>
    </div>
  )
}
