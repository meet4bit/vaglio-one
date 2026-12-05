import { useQuery } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, NavLink, useLocation } from 'react-router'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useMe } from '../lib/hooks'
import { LANGUAGES } from '../lib/i18n'
import type { Task } from '../lib/types'

// Menu prowadzi ścieżką walidacji: (1) zgłoszenie i rejestr, (2) analiza ryzyka, (3) materiały (opcjonalnie),
// (4) walidacja. Nadzór po walidacji jest osobną grupą, poza główną ścieżką.
const GROUPS: { label?: string; items: string[] }[] = [
  { items: ['dashboard', 'tasks'] },
  { label: 'path', items: ['systems', 'risks', 'vendors', 'impact', 'validations'] },
  { label: 'oversight', items: ['monitoring', 'incidents', 'changes', 'exceptions', 'reports'] },
]
/** Numer kroku ścieżki przy pozycji menu (materiały to jeden krok: dostawcy i powiązania). */

export const PATH_STEP: Record<string, number> = { systems: 1, risks: 2, vendors: 3, impact: 3, validations: 4 }
const BOTTOM = ['libraries', 'administration']
const PATHS: Record<string, string> = {
  dashboard: '/', tasks: '/tasks', systems: '/systems', vendors: '/vendors', impact: '/impact', risks: '/risks',
  validations: '/validations', exceptions: '/exceptions', changes: '/changes', monitoring: '/monitoring',
  incidents: '/incidents', reports: '/reports', libraries: '/libraries', administration: '/administration',
}
// Moduły bez działającej logiki w tej wersji
export const SOON = new Set<string>()

function useTheme() {
  const [theme, setTheme] = useState<string>(() => {
    try { return localStorage.getItem('vaglio.theme') ?? 'auto' } catch { return 'auto' }
  })
  useEffect(() => {
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches)
      document.documentElement.classList.toggle('dark', dark)
    }
    apply()
    try { localStorage.setItem('vaglio.theme', theme) } catch { /* tryb prywatny */ }
    const mq = matchMedia('(prefers-color-scheme: dark)')
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [theme])
  return [theme, setTheme] as const
}

export function Layout({ children }: { children: ReactNode }) {
  const { t, i18n } = useTranslation()
  const { signOut } = useAuth()
  const { data: me } = useMe()
  const { data: tasks } = useQuery({ queryKey: ['tasks'], queryFn: () => api.get<Task[]>('/v1/tasks'), enabled: !!me })
  const [open, setOpen] = useState(false)
  const [theme, setTheme] = useTheme()
  const loc = useLocation()
  useEffect(() => setOpen(false), [loc.pathname])

  const visible = new Set(me?.menu ?? [])
  const counts: Record<string, number> = {
    tasks: tasks?.length ?? 0,
    validations: tasks?.filter((x) => x.object === 'validation').length ?? 0,
    risks: tasks?.filter((x) => x.object === 'risk').length ?? 0,
    exceptions: tasks?.filter((x) => x.object === 'exception').length ?? 0,
    incidents: tasks?.filter((x) => x.object === 'incident').length ?? 0,
    changes: tasks?.filter((x) => x.object === 'change').length ?? 0,
  }

  const clockRunning = tasks?.some((x) => x.kind.startsWith('incident_classify') || x.kind.startsWith('incident_notify')) ?? false
  const link = (key: string) =>
    visible.has(key) && (
      <NavLink key={key} to={PATHS[key]} end={key === 'dashboard'} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
        <span>{PATH_STEP[key] && <span className="nav-step" aria-hidden>{PATH_STEP[key]}</span>}{t(`nav.${key}`)}</span>
        {SOON.has(key) ? <span className="nav-soon">{t('nav.soon')}</span> : counts[key] ? <span className={`nav-count${key === 'incidents' && clockRunning ? ' alert' : ''}`} aria-label={t('nav.countAria', { count: counts[key] })}>{counts[key]}</span> : null}
      </NavLink>
    )

  return (
    <div className="shell">
      {open && <div className="backdrop" onClick={() => setOpen(false)} />}
      <aside className={`sidebar${open ? ' open' : ''}`} aria-label={t('nav.aria')}>
        <Link to="/" className="brand" style={{ textDecoration: 'none' }}>
          <span className="brand-mark" aria-hidden>
            <svg width="18" height="18" viewBox="0 0 32 32"><path d="M8 9l8 15 8-15" fill="none" stroke="#fff" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </span>
          <span>
            <span className="brand-name">VAGLIO</span>
            <span className="brand-sub" style={{ display: 'block' }}>{t('app.tagline')}</span>
          </span>
        </Link>
        {me?.can.intake && <Link to="/intake" className="btn nav-cta">+ {t('nav.intake')}</Link>}
        {GROUPS.map((g, i) => {
          const items = g.items.filter((k) => visible.has(k))
          if (!items.length) return null
          return (
            <nav key={i} className="nav-group">
              {g.label && <div className="nav-group-label">{t(`nav.group.${g.label}`)}</div>}
              {items.map(link)}
            </nav>
          )
        })}
        <nav className="nav-group" style={{ borderTop: '1px solid #2E2550', paddingTop: 8 }}>{BOTTOM.map(link)}</nav>
        <div className="nav-footer">
          {me && (
            <div className="nav-user">
              <strong>{me.name}</strong>
              {t(`role.${me.role}`)}{me.line ? ` · ${t(`line.${me.line}`)}` : ''}
              {me.capabilities.length > 0 && <div>{me.capabilities.map((c) => t(`capability.${c}`)).join(', ')}</div>}
            </div>
          )}
          <div className="seg" role="group" aria-label={t('theme.label')}>
            {['auto', 'light', 'dark'].map((th) => (
              <button key={th} aria-pressed={theme === th} onClick={() => setTheme(th)}>{t(`theme.${th}`)}</button>
            ))}
          </div>
          <div className="seg" role="group" aria-label={t('language.label')}>
            {LANGUAGES.map((l) => (
              <button key={l.code} aria-pressed={i18n.resolvedLanguage === l.code} onClick={() => i18n.changeLanguage(l.code)} lang={l.code}>
                {l.code.toUpperCase()}
              </button>
            ))}
          </div>
          <button className="btn secondary small" onClick={() => signOut()}>{t('auth.signOut')}</button>
        </div>
      </aside>
      <div className="main">
        {me?.license && (me.license.status !== 'active' || (me.license.days_left ?? 99) <= 30) && (
          <div className={`license-banner ${me.license.status}`} role="status">
            <p>
              <strong>{t(`license.${me.license.status}.title`)}</strong>{' '}
              <span>{t(`license.${me.license.status}.lead`, {
                date: new Date((me.license.status === 'active' ? me.license.ends_at : me.license.status === 'grace' ? me.license.grace_until : me.license.restricted_from) ?? Date.now()).toLocaleDateString(i18n.resolvedLanguage),
                count: me.license.days_left ?? 0,
              })}</span>
            </p>
          </div>
        )}
        <header className="topbar">
          <div className="row">
            <button className="btn secondary small menu-toggle" onClick={() => setOpen(true)} aria-expanded={open}>{t('nav.menu')}</button>
            <span className="tenant">{me?.tenant.name}</span>
          </div>
        </header>
        <main className="content" id="main">{children}</main>
      </div>
    </div>
  )
}
