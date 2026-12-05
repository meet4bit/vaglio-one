import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Badge, Card, ErrorBox, Field, Loading, PageHead, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { fmtDateTime, shortHash } from '../lib/format'
import { useMe } from '../lib/hooks'
import { ChainStatus } from '../components/ChainStatus'
import type { ChainCheck, Person } from '../lib/types'

type User = Person & { email: string; active: boolean; sod_conflicts: string[]; relations: number }
type Event = { id: number; at: string; actor: Person | null; action: string; object_type: string | null; decision: string; hash: string }
type Tab = 'users' | 'audit'

export default function Admin() {
  const { t } = useTranslation()
  const { data: me } = useMe()
  const tabs: { key: Tab; label: string }[] = []
  if (me?.can.read_users) tabs.push({ key: 'users', label: t('admin.tab.users') })
  if (me?.can.read_audit || me?.role === 'admin') tabs.push({ key: 'audit', label: t('admin.tab.audit') })
  const [tab, setTab] = useState<Tab>(tabs[0]?.key ?? 'users')
  return (
    <>
      <PageHead title={t('nav.administration')} lead={t('admin.lead')} />
      {tabs.length > 1 && <Tabs<Tab> value={tab} onChange={setTab} items={tabs} />}
      {tab === 'users' ? <Users manage={!!me?.can.manage_users} myId={me?.id} /> : <Audit canVerify={!!me?.can.read_audit} isAdmin={me?.role === 'admin'} />}
    </>
  )
}

// Spójne z api/app/accounts.py: check_assignment (serwer i tak sprawdza każdą zmianę)
const ROLES = ['user', 'manager', 'business_owner', 'auditor', 'admin'] as const
const CAPS = ['validator', 'risk', 'security', 'compliance', 'dpo', 'committee'] as const
const LINES_FOR: Record<string, (string | null)[]> = {
  admin: [null], auditor: ['3'], business_owner: ['1'], user: ['1', '2'], manager: ['1', '2', 'organ'],
}
const capsAllowed = (role: string, line: string | null) =>
  role === 'admin' || role === 'auditor' || role === 'business_owner' ? []
    : CAPS.filter((c) => (c === 'committee' ? role === 'manager' && (line === '2' || line === 'organ') : line === '2'))

type Assignment = { role: string; line: string | null; capabilities: string[] }

function AssignmentFields({ value, onChange, idPrefix }: { value: Assignment; onChange: (v: Assignment) => void; idPrefix: string }) {
  const { t } = useTranslation()
  const lines = LINES_FOR[value.role]
  const allowed = capsAllowed(value.role, value.line)
  const setRole = (role: string) => {
    const line = LINES_FOR[role].includes(value.line) ? value.line : LINES_FOR[role][0]
    onChange({ role, line, capabilities: value.capabilities.filter((c) => (capsAllowed(role, line) as string[]).includes(c)) })
  }
  const setLine = (line: string | null) =>
    onChange({ ...value, line, capabilities: value.capabilities.filter((c) => (capsAllowed(value.role, line) as string[]).includes(c)) })
  return (
    <div className="admin-assign">
      <Field label={t('admin.col.role')} htmlFor={`${idPrefix}-role`}>
        <select id={`${idPrefix}-role`} value={value.role} onChange={(e) => setRole(e.target.value)}>
          {ROLES.map((r) => <option key={r} value={r}>{t(`role.${r}`)}</option>)}
        </select>
      </Field>
      <Field label={t('admin.col.line')} htmlFor={`${idPrefix}-line`}>
        <select id={`${idPrefix}-line`} value={value.line ?? ''} disabled={lines.length < 2} onChange={(e) => setLine(e.target.value || null)}>
          {lines.map((l) => <option key={l ?? 'none'} value={l ?? ''}>{l ? t(`line.${l}`) : '—'}</option>)}
        </select>
      </Field>
      <fieldset className="field">
        <legend>{t('admin.col.capabilities')}</legend>
        {allowed.length === 0 ? <span className="muted small">{t('admin.noCapabilities')}</span> : allowed.map((c) => (
          <label key={c} className="row small" style={{ gap: 6 }}>
            <input type="checkbox" checked={value.capabilities.includes(c)}
              onChange={(e) => onChange({ ...value, capabilities: e.target.checked ? [...value.capabilities, c] : value.capabilities.filter((x) => x !== c) })} />
            {t(`capability.${c}`)}
          </label>
        ))}
      </fieldset>
    </div>
  )
}

function InviteForm({ onDone }: { onDone: () => void }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const [f, setF] = useState({ email: '', display_name: '', job_title: '' })
  const [a, setA] = useState<Assignment>({ role: 'user', line: '1', capabilities: [] })
  const invite = useMutation({
    mutationFn: () => api.post<{ invitation_sent: boolean }>('/v1/admin/users', { ...f, ...a, lang: i18n.resolvedLanguage ?? 'pl' }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['admin-users'] }) },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); invite.mutate() }
  if (invite.data) {
    return (
      <div className="stack">
        <div className={`notice ${invite.data.invitation_sent ? 'pass' : 'warn'}`} role="status">
          {invite.data.invitation_sent ? t('admin.invite.sent', { email: f.email }) : t('admin.invite.notSent')}
        </div>
        <div className="row" style={{ gap: 8 }}>
          <button className="btn" onClick={() => { invite.reset(); setF({ email: '', display_name: '', job_title: '' }) }}>{t('admin.invite.another')}</button>
          <button className="btn ghost" onClick={onDone}>{t('common.close')}</button>
        </div>
      </div>
    )
  }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="admin-invite-grid">
        <Field label={t('admin.invite.name')} htmlFor="inv-name"><input id="inv-name" value={f.display_name} minLength={2} maxLength={200} onChange={(e) => setF({ ...f, display_name: e.target.value })} required /></Field>
        <Field label={t('auth.email')} htmlFor="inv-email"><input id="inv-email" type="email" value={f.email} maxLength={200} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
        <Field label={t('admin.invite.jobTitle')} htmlFor="inv-job"><input id="inv-job" value={f.job_title} maxLength={200} onChange={(e) => setF({ ...f, job_title: e.target.value })} /></Field>
      </div>
      <AssignmentFields value={a} onChange={setA} idPrefix="inv" />
      <p className="muted small">{t('admin.invite.note')}</p>
      {invite.error && <ErrorBox error={invite.error} />}
      <div className="row" style={{ gap: 8 }}>
        <button className="btn" type="submit" disabled={invite.isPending}>{t('admin.invite.submit')}</button>
        <button type="button" className="btn ghost" onClick={onDone}>{t('common.cancel')}</button>
      </div>
    </form>
  )
}

function UserRow({ u, manage, isMe }: { u: User; manage: boolean; isMe: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [edit, setEdit] = useState<Assignment | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const done = () => qc.invalidateQueries({ queryKey: ['admin-users'] })
  const patch = useMutation({
    mutationFn: (body: Partial<Assignment> & { active?: boolean }) => api.patch(`/v1/admin/users/${u.id}`, body),
    onSuccess: () => { setEdit(null); done() },
  })
  const resend = useMutation({
    mutationFn: () => api.post<{ invitation_sent: boolean }>(`/v1/admin/users/${u.id}/resend-invite`),
    onSuccess: (r) => setNote(r.invitation_sent ? t('admin.invite.resent') : t('admin.invite.notSent')),
  })
  const err = patch.error ?? resend.error
  return (
    <>
      <tr className={u.active ? undefined : 'muted'}>
        <td>{u.name}{!u.active && <> <Badge>{t('admin.inactive')}</Badge></>}<div className="muted small">{u.job_title} · {u.email}</div></td>
        <td>{t(`role.${u.role}`)}</td>
        <td>{u.line ? t(`line.${u.line}`) : '—'}</td>
        <td className="small">{u.capabilities.map((c) => t(`capability.${c}`)).join(', ') || '—'}</td>
        <td>{u.sod_conflicts.length ? u.sod_conflicts.map((c) => <Badge key={c} tone="fail">{t(`admin.sod.${c}`)}</Badge>) : <Badge tone="pass">{t('admin.noConflicts')}</Badge>}</td>
        {manage && (
          <td className="nowrap">
            <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
              <button className="btn ghost small" onClick={() => setEdit(edit ? null : { role: u.role, line: u.line, capabilities: u.capabilities })}>{t('common.edit')}</button>
              {u.active && <button className="btn ghost small" disabled={resend.isPending} onClick={() => resend.mutate()}>{t('admin.invite.resend')}</button>}
              {!isMe && (
                <button className="btn ghost small" disabled={patch.isPending}
                  onClick={() => (u.active ? window.confirm(t('admin.deactivateConfirm', { name: u.name })) : true) && patch.mutate({ active: !u.active })}>
                  {u.active ? t('admin.deactivate') : t('admin.activate')}
                </button>
              )}
            </div>
          </td>
        )}
      </tr>
      {(edit || note || err) && (
        <tr>
          <td colSpan={manage ? 6 : 5}>
            <div className="stack" style={{ gap: 8 }}>
              {note && <div className="notice pass small" role="status">{note}</div>}
              {err && <ErrorBox error={err} />}
              {edit && (
                <form className="stack" onSubmit={(e) => { e.preventDefault(); patch.mutate(edit) }}>
                  <AssignmentFields value={edit} onChange={setEdit} idPrefix={`u-${u.id}`} />
                  <div className="row" style={{ gap: 8 }}>
                    <button className="btn small" type="submit" disabled={patch.isPending}>{t('common.save')}</button>
                    <button type="button" className="btn ghost small" onClick={() => setEdit(null)}>{t('common.cancel')}</button>
                  </div>
                </form>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

function Users({ manage, myId }: { manage: boolean; myId?: string }) {
  const { t } = useTranslation()
  const [inviting, setInviting] = useState(false)
  const q = useQuery({ queryKey: ['admin-users'], queryFn: () => api.get<User[]>('/v1/admin/users') })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  return (
    <div className="stack">
      {manage && (
        <Card title={t('admin.invite.title')} actions={!inviting && <button className="btn small" onClick={() => setInviting(true)}>{t('admin.invite.open')}</button>}>
          {inviting ? <InviteForm onDone={() => setInviting(false)} /> : <p className="muted small">{t('admin.invite.lead')}</p>}
        </Card>
      )}
      <Card title={t('admin.users', { count: q.data!.length })}>
        <p className="muted small" style={{ marginBottom: 12 }}>{t('admin.usersLead')}</p>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>{t('admin.col.person')}</th><th>{t('admin.col.role')}</th><th>{t('admin.col.line')}</th><th>{t('admin.col.capabilities')}</th><th>{t('admin.col.sod')}</th>{manage && <th>{t('admin.col.actions')}</th>}</tr></thead>
            <tbody>
              {q.data!.map((u) => <UserRow key={u.id} u={u} manage={manage} isMe={u.id === myId} />)}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

function Audit({ canVerify, isAdmin }: { canVerify: boolean; isAdmin: boolean }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['audit'], queryFn: () => api.get<Event[]>('/v1/admin/audit?limit=200') })
  const verify = useQuery({ queryKey: ['audit-verify'], queryFn: () => api.get<ChainCheck>('/v1/admin/audit/verify'), enabled: canVerify })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorBox error={q.error} />
  return (
    <Card title={t('admin.audit')}>
      <div className="stack">
        {isAdmin && <p className="notice small">{t('admin.adminOwnOnly')}</p>}
        {verify.data && (
          <ChainStatus data={verify.data} validText={t('admin.chainValid', { count: verify.data.checked })}
            brokenText={t('admin.chainBroken', { id: verify.data.broken_at })} />
        )}
        <p className="muted small">{t('admin.auditLead')}</p>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>#</th><th>{t('audit.col.at')}</th><th>{t('audit.col.actor')}</th><th>{t('audit.col.action')}</th><th>{t('audit.col.decision')}</th><th>{t('audit.col.hash')}</th></tr></thead>
            <tbody>
              {q.data!.map((e) => (
                <tr key={e.id}>
                  <td className="mono">{e.id}</td>
                  <td className="nowrap small">{fmtDateTime(e.at)}</td>
                  <td className="small">{e.actor?.name ?? '—'}</td>
                  <td className="small">{t(`auditAction.${e.action}`, { defaultValue: e.action.startsWith('deny.') ? t('auditAction.deny', { code: t(`errors.${e.action.slice(5)}`, { defaultValue: e.action.slice(5) }) }) : e.action })}</td>
                  <td>{e.decision === 'deny' ? <Badge tone="fail">{t('audit.deny')}</Badge> : <Badge tone="pass">{t('audit.allow')}</Badge>}</td>
                  <td className="hash">{shortHash(e.hash)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Card>
  )
}
