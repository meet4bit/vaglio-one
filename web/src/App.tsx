import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, Route, Routes, useLocation } from 'react-router'
import { Layout } from './components/Layout'
import { ErrorBox, Loading } from './components/ui'
import { useAuth } from './lib/auth'
import { useMe } from './lib/hooks'
import Admin from './pages/Admin'
import Dashboard from './pages/Dashboard'
import ExceptionDetail from './pages/ExceptionDetail'
import ChangeDetail from './pages/ChangeDetail'
import Changes from './pages/Changes'
import Exceptions from './pages/Exceptions'
import IncidentDetail from './pages/IncidentDetail'
import Impact from './pages/Impact'
import Incidents from './pages/Incidents'
import Monitoring from './pages/Monitoring'
import Intake from './pages/Intake'
import Libraries from './pages/Libraries'
import Login from './pages/Login'
import Onboarding from './pages/Onboarding'
import { LegalAccept, LegalWaiting, MfaSetup, OrgSetup } from './pages/AccountGates'
import Placeholder from './pages/Placeholder'
import Reports from './pages/Reports'
import RiskDetail from './pages/RiskDetail'
import Risks from './pages/Risks'
import SystemDetail from './pages/SystemDetail'
import Systems from './pages/Systems'
import Tasks from './pages/Tasks'
import ValidationDetail from './pages/ValidationDetail'
import Validations from './pages/Validations'
import Vendors from './pages/Vendors'

export default function App() {
  const { user, ready } = useAuth()
  const qc = useQueryClient()
  const { t } = useTranslation()

  // Wylogowanie lub zmiana konta czyści dane poprzedniej osoby. Nie czyścimy przy samym zalogowaniu:
  // efekty dzieci biegną przed tym efektem, więc clear() usunąłby zapytanie /me, które Authed właśnie
  // wysłał, i ekran zostałby na „Wczytywanie…” (w dev StrictMode to maskuje, w buildzie produkcyjnym nie).
  const prevUid = useRef(user?.uid)
  useEffect(() => {
    if (prevUid.current && prevUid.current !== user?.uid) qc.clear()
    prevUid.current = user?.uid
  }, [user?.uid, qc])

  const loc = useLocation()
  if (!ready) return <div className="login"><Loading /></div>
  // Link z zaproszenia albo resetu hasła: hasło, TOTP i ponowne logowanie, niezależnie od bieżącej sesji
  if (loc.pathname === '/onboarding') return <Onboarding />
  // Niezalogowany na adresie aplikacji: logowanie, a po nim powrót pod ten adres
  if (!user) return loc.pathname === '/login' ? <Login /> : <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />
  return <Authed key={user.uid} t={t} />
}

function Authed({ t }: { t: (k: string) => string }) {
  const me = useMe()
  const loc = useLocation()
  // Znaczniki SEO strony publicznej (z prerenderu lub index.html) nie dotyczą aplikacji po zalogowaniu
  useEffect(() => {
    document.querySelectorAll('[data-seo]').forEach((el) => el.remove())
    document.title = 'VAGLIO'
  }, [])
  if (me.isLoading) return <div className="login"><Loading /></div>
  if (me.error) {
    return (
      <div className="login">
        <div className="card stack" style={{ maxWidth: 480 }}>
          <h1>{t('auth.noAccess')}</h1>
          <ErrorBox error={me.error} />
        </div>
      </div>
    )
  }
  const m = me.data!
  // Serwer wymaga TOTP, a sesja zaczęła się bez niego: najpierw drugi składnik (inne dane API i tak odrzuci)
  if (m.mfa?.required && !m.mfa.used) return <MfaSetup />
  // Nowa organizacja: administrator potwierdza nazwę i sektor, zanim zaprosi zespół
  if (m.role === 'admin' && m.tenant.onboarded === false) return <OrgSetup me={m} />
  // Nowa wersja Regulaminu lub Umowy powierzenia: akceptuje administrator, pozostali czekają (wariant A;
  // bez umowy powierzenia API i tak odrzuca pracę na danych: 403 legal_acceptance_required)
  if ((m.legal?.pending.length ?? 0) > 0) return m.role === 'admin' ? <LegalAccept me={m} /> : <LegalWaiting me={m} />
  // Licencja ograniczona: dostępne jest tylko zarządzanie organizacją
  if (m.license?.status === 'restricted' && loc.pathname !== '/administration') return <Navigate to="/administration" replace />
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/login" element={<AfterLogin />} />
        <Route path="/tasks" element={<Tasks />} />
        <Route path="/systems" element={<Systems />} />
        <Route path="/systems/:id" element={<SystemDetail />} />
        <Route path="/intake" element={<Intake />} />
        <Route path="/vendors" element={<Vendors />} />
        <Route path="/risks" element={<Risks />} />
        <Route path="/risks/new" element={<RiskDetail />} />
        <Route path="/risks/:id" element={<RiskDetail />} />
        <Route path="/validations" element={<Validations />} />
        <Route path="/validations/:id" element={<ValidationDetail />} />
        <Route path="/exceptions" element={<Exceptions />} />
        <Route path="/exceptions/new" element={<ExceptionDetail />} />
        <Route path="/exceptions/:id" element={<ExceptionDetail />} />
        <Route path="/impact" element={<Impact />} />
        <Route path="/changes" element={<Changes />} />
        <Route path="/changes/new" element={<ChangeDetail />} />
        <Route path="/changes/:id" element={<ChangeDetail />} />
        <Route path="/monitoring" element={<Monitoring />} />
        <Route path="/incidents" element={<Incidents />} />
        <Route path="/incidents/new" element={<IncidentDetail />} />
        <Route path="/incidents/:id" element={<IncidentDetail />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/libraries" element={<Libraries />} />
        <Route path="/administration" element={<Admin />} />
        <Route path="/:module" element={<Placeholder />} />
      </Routes>
    </Layout>
  )
}

/** Po zalogowaniu wraca pod adres, z którego przekierowano na logowanie (tylko ścieżki tej aplikacji). */
function AfterLogin() {
  const from = (useLocation().state as { from?: string } | null)?.from
  return <Navigate to={from && from.startsWith('/') && !from.startsWith('//') ? from : '/'} replace />
}
