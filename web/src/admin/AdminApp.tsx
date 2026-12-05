/**
 * Panel zespołu VAGLIO: organizacje, administratorzy organizacji, licencje Pro, Baza wiedzy (CMS),
 * dziennik panelu.
 * Narzędzie wewnętrzne, tylko po polsku. Dostęp: Cloudflare Access (domeny zespołu), potem konto z rolą vaglio-admin
 * (hasło i TOTP, ekrany jak w aplikacji). Link z zaproszenia albo resetu hasła prowadzi na /onboarding.
 */
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useState, type FormEvent, type ReactNode } from 'react'
import { useAuth } from '../lib/auth'
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation, useNavigate, useParams } from 'react-router'
import {
  ACTIONS, NOTICES, SECTORS, STATUS, endOfDay, errorText, fmtDate, fmtDateTime, fmtNip, papi, plusYears,
  type AuditRow, type LegalRow, type LicenseState, type TenantDetail, type TenantRow,
} from './api'
import DataExport from './DataExport'

const Login = lazy(() => import('../pages/Login'))
// Baza wiedzy (CMS): osobny fragment paczki, razem ze stylami strony publicznej do podglądu
const KbList = lazy(() => import('./KbList'))
const KbEditor = lazy(() => import('./KbEditor'))
const Onboarding = lazy(() => import('../pages/Onboarding'))

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } })

export default function AdminApp() {
  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Suspense fallback={<Loading />}>
          <Gate />
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

function Loading() {
  return <div className="login"><p className="muted">Wczytywanie…</p></div>
}

/** Ekran zależny od sesji: onboarding z linku, logowanie (hasło + TOTP), sprawdzenie roli vaglio-admin, panel. */
function Gate() {
  const { pathname } = useLocation()
  const { user, ready } = useAuth()
  if (pathname === '/onboarding') return <Onboarding />
  if (!ready) return <Loading />
  if (!user) return <Login panel />
  return <Session key={user.uid} />
}

function Session() {
  const { signOut } = useAuth()
  const me = useQuery({ queryKey: ['p-me'], queryFn: () => papi.get<{ email: string }>('/me'), retry: false })
  if (me.isLoading) return <Loading />
  if (me.error) {
    return (
      <div className="login">
        <div className="card stack" style={{ maxWidth: 520 }}>
          <h1>Brak dostępu do panelu</h1>
          <div className="notice fail" role="alert">{errorText(me.error)}</div>
          <div><button className="btn secondary" onClick={() => { qc.clear(); signOut() }}>Zaloguj się na inne konto</button></div>
        </div>
      </div>
    )
  }
  return (
    <Shell email={me.data!.email}>
      <Suspense fallback={<p className="muted">Wczytywanie…</p>}>
      <Routes>
        <Route path="/" element={<Tenants />} />
        <Route path="/new" element={<NewTenant />} />
        <Route path="/org/:id" element={<TenantPage />} />
        <Route path="/kb" element={<KbList />} />
        <Route path="/kb/:id" element={<KbEditor />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="*" element={<Tenants />} />
      </Routes>
      </Suspense>
    </Shell>
  )
}

function Shell({ email, children }: { email: string; children: ReactNode }) {
  const { signOut } = useAuth()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  const [seen, setSeen] = useState(pathname)
  if (seen !== pathname) { setSeen(pathname); setOpen(false) }
  return (
    <div className="shell">
      {open && <div className="backdrop" onClick={() => setOpen(false)} aria-hidden />}
      <aside className={`sidebar${open ? ' open' : ''}`} aria-label="Nawigacja panelu">
        <div className="brand">
          <span className="brand-mark" aria-hidden>V</span>
          <div><div className="brand-name">VAGLIO</div><div className="brand-sub">Panel zespołu</div></div>
        </div>
        <nav className="nav-group">
          <NavLink className="nav-link" to="/" end>Organizacje</NavLink>
          <NavLink className="nav-link" to="/new">Nowa organizacja</NavLink>
          <NavLink className="nav-link" to="/kb">Baza wiedzy</NavLink>
          <NavLink className="nav-link" to="/audit">Dziennik panelu</NavLink>
        </nav>
        <div className="nav-footer">
          <div className="nav-user"><strong>{email}</strong>vaglio-admin</div>
          <button className="btn secondary small" onClick={async () => {
            // Najpierw konto panelu, potem sesja Cloudflare Access
            qc.clear()
            await signOut()
            window.location.assign('/cdn-cgi/access/logout')
          }}>Wyloguj</button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="row">
            <button className="btn secondary small menu-toggle" onClick={() => setOpen(true)} aria-expanded={open}>Menu</button>
            <span className="tenant">Panel zespołu VAGLIO</span>
          </div>
          <span className="badge info">Wewnętrzne</span>
        </header>
        <main className="content" id="main">
          {children}
        </main>
      </div>
    </div>
  )
}

function Head({ title, lead, actions }: { title: string; lead?: string; actions?: ReactNode }) {
  return (
    <div className="page-head row between" style={{ alignItems: 'flex-end', gap: 16, flexWrap: 'wrap' }}>
      <div><h1>{title}</h1>{lead && <p className="lead">{lead}</p>}</div>
      {actions}
    </div>
  )
}

function Card({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="card">
      <div className="card-head"><h2>{title}</h2>{actions && <div className="row">{actions}</div>}</div>
      {children}
    </section>
  )
}

function Err({ error }: { error: unknown }) {
  return error ? <div className="notice fail" role="alert">{errorText(error)}</div> : null
}

function LicenseBadge({ s }: { s: LicenseState }) {
  const st = STATUS[s.status]
  const until = s.status === 'active' ? s.ends_at : s.status === 'grace' ? s.grace_until : s.status === 'suspended' ? s.restricted_from : null
  return (
    <span className="row" style={{ gap: 6 }}>
      <span className={`badge ${st.tone}`}>{st.label}</span>
      {until && <span className="muted small">do {fmtDate(until)}{s.days_left != null && ` (${s.days_left} dni)`}</span>}
      {!s.ends_at && <span className="muted small">brak licencji</span>}
    </span>
  )
}

// --- Organizacje ---------------------------------------------------------------------------------

function Tenants() {
  const q = useQuery({ queryKey: ['p-tenants'], queryFn: () => papi.get<TenantRow[]>('/tenants') })
  const [filter, setFilter] = useState('')
  const needle = filter.toLowerCase().replace(/[\s-]/g, '')
  const rows = (q.data ?? []).filter((t) => `${t.name} ${t.slug} ${t.nip ?? ''}`.toLowerCase().replace(/[\s-]/g, '').includes(needle))
  return (
    <>
      <Head title="Organizacje" lead="Stan licencji, liczba osób i ostatnia aktywność. Zespół VAGLIO nie widzi treści klientów."
        actions={<Link className="btn" to="/new">Nowa organizacja</Link>} />
      <Card title={`Organizacje (${q.data?.length ?? 0})`} actions={
        <input type="text" role="searchbox" placeholder="Szukaj" aria-label="Szukaj organizacji" value={filter} onChange={(e) => setFilter(e.target.value)} />}>
        {q.isLoading ? <p className="muted">Wczytywanie…</p> : <Err error={q.error} />}
        {q.data && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Organizacja</th><th>Sektor</th><th>Licencja</th><th>Umowa powierzenia</th><th>Osoby</th><th>Ostatnia aktywność</th></tr></thead>
              <tbody>
                {rows.map((t) => (
                  <tr key={t.id}>
                    <td><Link to={`/org/${t.id}`}><strong>{t.name}</strong></Link><div className="muted small mono">{t.slug}{t.nip && ` · NIP ${fmtNip(t.nip)}`}{!t.onboarded && ' · czeka na pierwsze logowanie'}</div></td>
                    <td>{SECTORS[t.sector] ?? t.sector}</td>
                    <td><LicenseBadge s={t.license} /></td>
                    <td><LegalCell l={t.legal} /></td>
                    <td>{t.people}<div className="muted small">administratorzy: {t.admins}</div></td>
                    <td>{fmtDateTime(t.last_activity)}</td>
                  </tr>
                ))}
                {rows.length === 0 && <tr><td colSpan={6} className="muted">Brak organizacji.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}

const slugify = (s: string) =>
  s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/ł/g, 'l').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80)

function NewTenant() {
  const navigate = useNavigate()
  const client = useQueryClient()
  const [f, setF] = useState({ name: '', slug: '', sector: 'bank', admin_name: '', admin_email: '', lang: 'pl', ends: plusYears(new Date(), 1), note: '', nip: '' })
  const [slugTouched, setSlugTouched] = useState(false)
  const create = useMutation({
    mutationFn: () => papi.post<{ id: string; invitation_sent: boolean }>('/tenants', {
      name: f.name, slug: f.slug, sector: f.sector, admin_name: f.admin_name, admin_email: f.admin_email,
      lang: f.lang, license_ends_at: endOfDay(f.ends), note: f.note || null, nip: f.nip || null,
    }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ['p-tenants'] })
      navigate(`/org/${r.id}`, { state: { invited: r.invitation_sent } })
    },
  })
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (window.confirm(`Utworzyć organizację „${f.name}” i wysłać zaproszenie do ${f.admin_email}?`)) create.mutate()
  }
  return (
    <>
      <Head title="Nowa organizacja" lead="Organizacja z licencją Pro i pierwszym administratorem. Administrator dostanie e-mail z linkiem do ustawienia hasła i TOTP." />
      <form className="card stack" onSubmit={submit} style={{ maxWidth: 760 }}>
        <div className="grid-2">
          <div className="field"><label htmlFor="n">Nazwa organizacji</label>
            <input id="n" type="text" required minLength={2} maxLength={200} value={f.name}
              onChange={(e) => setF({ ...f, name: e.target.value, slug: slugTouched ? f.slug : slugify(e.target.value) })} /></div>
          <div className="field"><label htmlFor="s">Identyfikator</label>
            <input id="s" type="text" className="mono" required pattern="[a-z0-9-]{3,80}" value={f.slug} onChange={(e) => { setSlugTouched(true); set('slug')(e) }} />
            <span className="hint">Małe litery, cyfry i myślniki. Nie zmienia się później.</span></div>
        </div>
        <div className="grid-2">
          <div className="field"><label htmlFor="sec">Sektor</label>
            <select id="sec" value={f.sector} onChange={set('sector')}>{Object.entries(SECTORS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div className="field"><label htmlFor="nip">NIP (opcjonalnie)</label>
            <input id="nip" type="text" inputMode="numeric" className="mono" maxLength={20} placeholder="123-456-78-90" value={f.nip} onChange={set('nip')} />
            <span className="hint">Można uzupełnić później w danych organizacji.</span></div>
        </div>
        <h2 style={{ fontSize: '1rem', margin: '8px 0 0' }}>Pierwszy administrator</h2>
        <div className="grid-2">
          <div className="field"><label htmlFor="an">Imię i nazwisko</label><input id="an" type="text" required minLength={2} maxLength={200} value={f.admin_name} onChange={set('admin_name')} /></div>
          <div className="field"><label htmlFor="ae">E-mail</label><input id="ae" type="email" required maxLength={200} value={f.admin_email} onChange={set('admin_email')} /></div>
        </div>
        <div className="field"><label htmlFor="lang">Język zaproszenia</label>
          <select id="lang" value={f.lang} onChange={set('lang')}><option value="pl">Polski</option><option value="en">English</option></select></div>
        <h2 style={{ fontSize: '1rem', margin: '8px 0 0' }}>Licencja Pro</h2>
        <div className="grid-2">
          <div className="field"><label htmlFor="end">Koniec licencji</label><input id="end" type="date" required value={f.ends} onChange={set('ends')} /></div>
          <div className="field"><label htmlFor="note">Notatka (umowa, faktura)</label><input id="note" type="text" maxLength={1000} value={f.note} onChange={set('note')} /></div>
        </div>
        <Err error={create.error} />
        <div className="row" style={{ gap: 8 }}>
          <button className="btn" type="submit" disabled={create.isPending}>Utwórz i wyślij zaproszenie</button>
          <Link className="btn ghost" to="/">Anuluj</Link>
        </div>
      </form>
    </>
  )
}

// --- Organizacja ---------------------------------------------------------------------------------

function TenantPage() {
  const { id = '' } = useParams()
  const q = useQuery({ queryKey: ['p-tenant', id], queryFn: () => papi.get<TenantDetail>(`/tenants/${id}`) })
  if (q.isLoading) return <p className="muted">Wczytywanie…</p>
  if (q.error) return <Err error={q.error} />
  const t = q.data!
  const invited = (history.state?.usr as { invited?: boolean } | undefined)?.invited
  return (
    <>
      <Head title={t.name} lead={`${SECTORS[t.sector] ?? t.sector} · ${t.slug}${t.nip ? ` · NIP ${fmtNip(t.nip)}` : ''} · osoby: ${t.people}${t.onboarded ? '' : ' · administrator jeszcze się nie zalogował'}`}
        actions={<LicenseBadge s={t.license} />} />
      {invited !== undefined && (
        <div className={`notice ${invited ? 'pass' : 'warn'}`} role="status">
          {invited ? 'Organizacja utworzona, zaproszenie wysłane.' : 'Organizacja utworzona, ale zaproszenie nie wyszło. Wyślij je ponownie poniżej.'}
        </div>
      )}
      <div className="grid-2" style={{ alignItems: 'start' }}>
        <Licenses t={t} />
        <Admins t={t} />
      </div>
      <div className="grid-2" style={{ alignItems: 'start' }}>
        <Card title="Przypomnienia o licencji">
          {t.notices.length === 0 ? <p className="muted small">Jeszcze nic nie wysłano. Przypomnienia idą codziennie rano: 30, 14, 7 i 1 dzień przed końcem, w dniu końca, 7 dni przed zawieszeniem, przy zawieszeniu, 14 dni przed ograniczeniem i przy ograniczeniu.</p> : (
            <div className="table-wrap"><table className="table"><thead><tr><th>Rodzaj</th><th>Wysłano</th><th>Adresaci</th></tr></thead>
              <tbody>{t.notices.map((n) => <tr key={n.kind + n.sent_at}><td>{NOTICES[n.kind] ?? n.kind}</td><td>{fmtDateTime(n.sent_at)}</td><td>{n.recipients}</td></tr>)}</tbody></table></div>
          )}
        </Card>
        <TenantData t={t} />
      </div>
      <LegalCard l={t.legal} />
      <DataExport tenantId={t.id} tenantName={t.name} />
    </>
  )
}

function Licenses({ t }: { t: TenantDetail }) {
  const client = useQueryClient()
  const lastEnd = t.licenses[0]?.ends_at
  const base = lastEnd && new Date(lastEnd) > new Date() ? new Date(lastEnd) : new Date()
  const [ends, setEnds] = useState(plusYears(base, 1))
  const [note, setNote] = useState('')
  const add = useMutation({
    mutationFn: () => papi.post(`/tenants/${t.id}/licenses`, { ends_at: endOfDay(ends), note: note || null }),
    onSuccess: () => { setNote(''); client.invalidateQueries({ queryKey: ['p-tenant', t.id] }); client.invalidateQueries({ queryKey: ['p-tenants'] }) },
  })
  return (
    <Card title="Licencja Pro">
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (window.confirm(`Dodać licencję do ${fmtDate(endOfDay(ends))}?`)) add.mutate() }}>
        <p className="muted small">{lastEnd && new Date(lastEnd) > new Date()
          ? `Przedłużenie zacznie się ${fmtDate(lastEnd)}, po końcu obecnej licencji.`
          : 'Licencja zacznie się od razu.'}</p>
        <div className="grid-2">
          <div className="field"><label htmlFor="le">Koniec</label><input id="le" type="date" required value={ends} onChange={(e) => setEnds(e.target.value)} /></div>
          <div className="field"><label htmlFor="ln">Notatka</label><input id="ln" type="text" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></div>
        </div>
        <Err error={add.error} />
        <div><button className="btn small" type="submit" disabled={add.isPending}>{lastEnd ? 'Przedłuż licencję' : 'Dodaj licencję'}</button></div>
      </form>
      <div className="table-wrap" style={{ marginTop: 16 }}><table className="table">
        <thead><tr><th>Okres</th><th>Dodał</th><th>Notatka</th></tr></thead>
        <tbody>
          {t.licenses.map((x) => <tr key={x.id}><td className="nowrap">{fmtDate(x.starts_at)} – {fmtDate(x.ends_at)}</td><td className="small">{x.created_by}<div className="muted">{fmtDateTime(x.created_at)}</div></td><td className="small">{x.note ?? '—'}</td></tr>)}
          {t.licenses.length === 0 && <tr><td colSpan={3} className="muted">Brak licencji: organizacja ma dostęp tylko do zarządzania osobami.</td></tr>}
        </tbody>
      </table></div>
    </Card>
  )
}

function Admins({ t }: { t: TenantDetail }) {
  const client = useQueryClient()
  const [f, setF] = useState({ email: '', name: '' })
  const [note, setNote] = useState<string | null>(null)
  const add = useMutation({
    mutationFn: () => papi.post<{ invitation_sent: boolean; promoted: boolean }>(`/tenants/${t.id}/admins`, { ...f, lang: 'pl' }),
    onSuccess: (r) => {
      setNote(r.promoted ? 'Osoba z organizacji dostała rolę administratora (bez linii obrony i uprawnień funkcjonalnych).'
        : r.invitation_sent ? 'Zaproszenie wysłane.' : 'Konto założone, ale zaproszenie nie wyszło. Wyślij ponownie.')
      setF({ email: '', name: '' })
      client.invalidateQueries({ queryKey: ['p-tenant', t.id] })
    },
  })
  const resend = useMutation({
    mutationFn: (pid: string) => papi.post<{ invitation_sent: boolean }>(`/tenants/${t.id}/admins/${pid}/resend`),
    onSuccess: (r) => setNote(r.invitation_sent ? 'Wysłano nowy link z zaproszeniem.' : 'Zaproszenie nie wyszło.'),
  })
  return (
    <Card title="Administratorzy organizacji">
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Osoba</th><th /></tr></thead>
        <tbody>
          {t.admins.map((a) => (
            <tr key={a.id} className={a.active ? undefined : 'muted'}>
              <td>{a.name}{!a.active && ' (nieaktywne)'}<div className="muted small">{a.email}</div></td>
              <td className="nowrap">{a.active && <button className="btn ghost small" disabled={resend.isPending} onClick={() => resend.mutate(a.id)}>Wyślij zaproszenie ponownie</button>}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
      {note && <div className="notice pass small" role="status" style={{ marginTop: 12 }}>{note}</div>}
      <Err error={add.error ?? resend.error} />
      <form className="stack" style={{ marginTop: 16 }} onSubmit={(e) => { e.preventDefault(); if (window.confirm(`Nadać rolę administratora: ${f.email}?`)) add.mutate() }}>
        <p className="muted small">Nowy adres dostaje zaproszenie. Osoba, która już jest w tej organizacji, dostaje rolę administratora.</p>
        <div className="grid-2">
          <div className="field"><label htmlFor="ad-n">Imię i nazwisko</label><input id="ad-n" type="text" required minLength={2} maxLength={200} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
          <div className="field"><label htmlFor="ad-e">E-mail</label><input id="ad-e" type="email" required maxLength={200} value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></div>
        </div>
        <div><button className="btn small" type="submit" disabled={add.isPending}>Dodaj administratora</button></div>
      </form>
    </Card>
  )
}

const LEGAL_DOCS = { terms: 'Regulamin', dpa: 'Umowa powierzenia' } as const

/** Umowa powierzenia na liście organizacji: wersja, data i kto zaakceptował; ostrzeżenie, gdy czeka */
function LegalCell({ l }: { l: LegalRow }) {
  const dpa = l.accepted.dpa
  return (
    <>
      {dpa ? <>{dpa.version}<div className="muted small">{fmtDate(dpa.at)} · {dpa.by}</div></> : <span className="muted">—</span>}
      {l.pending.length > 0 && <div className="small" style={{ color: 'var(--color-warning, inherit)' }}>czeka na akceptację</div>}
    </>
  )
}

/** Dowody akceptacji dokumentów. Zespół VAGLIO nie akceptuje za klienta: robi to jego administrator w aplikacji. */
function LegalCard({ l }: { l: LegalRow }) {
  return (
    <Card title="Regulamin i Umowa powierzenia">
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Dokument</th><th>Bieżąca wersja</th><th>Zaakceptowana</th><th>Kto i kiedy</th></tr></thead>
        <tbody>{(Object.keys(LEGAL_DOCS) as (keyof typeof LEGAL_DOCS)[]).map((d) => {
          const a = l.accepted[d]
          return (
            <tr key={d}>
              <td>{LEGAL_DOCS[d]}</td>
              <td>{l.current[d] ?? <span className="muted">nieopublikowana</span>}</td>
              <td>{a ? a.version : '—'}{l.pending.includes(d) && <div className="small">czeka na akceptację</div>}</td>
              <td>{a ? <>{a.by}<div className="muted small">{fmtDateTime(a.at)}</div></> : '—'}</td>
            </tr>
          )
        })}</tbody>
      </table></div>
      <p className="muted small">Akceptuje administrator organizacji w aplikacji. Do tego czasu użytkownicy klienta nie mają dostępu do danych.</p>
    </Card>
  )
}

function TenantData({ t }: { t: TenantDetail }) {
  const client = useQueryClient()
  const [f, setF] = useState({ name: t.name, sector: t.sector, nip: fmtNip(t.nip).replace('—', '') })
  const save = useMutation({
    mutationFn: () => papi.patch(`/tenants/${t.id}`, { ...f, nip: f.nip.trim() }),
    onSuccess: () => { client.invalidateQueries({ queryKey: ['p-tenant', t.id] }); client.invalidateQueries({ queryKey: ['p-tenants'] }) },
  })
  const changed = f.name !== t.name || f.sector !== t.sector || f.nip.replace(/[\s-]/g, '') !== (t.nip ?? '')
  return (
    <Card title="Dane organizacji">
      <form className="stack" onSubmit={(e) => {
        e.preventDefault()
        if (f.sector === t.sector || window.confirm('Zmiana sektora zmienia wymogi regulacyjne (DORA, Rekomendacja W) dla całej organizacji. Kontynuować?')) save.mutate()
      }}>
        <div className="field"><label htmlFor="tn">Nazwa</label><input id="tn" type="text" required minLength={2} maxLength={200} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
        <div className="field"><label htmlFor="ts">Sektor</label>
          <select id="ts" value={f.sector} onChange={(e) => setF({ ...f, sector: e.target.value })}>{Object.entries(SECTORS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        <div className="field"><label htmlFor="tnip">NIP</label>
          <input id="tnip" type="text" inputMode="numeric" className="mono" maxLength={20} placeholder="123-456-78-90" value={f.nip} onChange={(e) => setF({ ...f, nip: e.target.value })} />
          <span className="hint">Puste pole usuwa NIP.</span></div>
        <Err error={save.error} />
        <div><button className="btn small" type="submit" disabled={!changed || save.isPending}>Zapisz</button></div>
      </form>
    </Card>
  )
}

// --- Dziennik ------------------------------------------------------------------------------------

function Audit() {
  const q = useQuery({ queryKey: ['p-audit'], queryFn: () => papi.get<AuditRow[]>('/audit') })
  return (
    <>
      <Head title="Dziennik panelu" lead="Każda zmiana w panelu, tylko do dopisywania." />
      <Card title="Ostatnie wpisy">
        {q.isLoading ? <p className="muted">Wczytywanie…</p> : <Err error={q.error} />}
        {q.data && (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Kiedy</th><th>Kto</th><th>Działanie</th><th>Organizacja</th><th>Szczegóły</th></tr></thead>
              <tbody>
                {q.data.map((a) => (
                  <tr key={a.id}>
                    <td className="nowrap">{fmtDateTime(a.at)}</td><td className="small">{a.actor}</td>
                    <td>{ACTIONS[a.action] ?? a.action}</td><td>{a.tenant ?? '—'}</td>
                    <td className="small mono" style={{ maxWidth: 360, overflowWrap: 'anywhere' }}>{JSON.stringify(a.details)}</td>
                  </tr>
                ))}
                {q.data.length === 0 && <tr><td colSpan={5} className="muted">Brak wpisów.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
