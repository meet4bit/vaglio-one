import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'
import { Card, ClassBadge, ErrorBox, Field, PageHead } from '../components/ui'
import { api } from '../lib/api'
import { useAction, useCatalog, useMe, usePeople } from '../lib/hooks'
import type { Classification, Vendor } from '../lib/types'
import { reasonText } from './SystemDetail'

const EMPTY = {
  name: '', purpose: '', department: '', owner_id: '', deployment: 'vendor', vendor_id: '', model_name: '', model_version: '',
  is_ai: true, prohibited: [] as string[], annex_area: '', art6_exemptions: [] as string[], profiling: false,
  interacts_with_people: false, generates_content: false, personal_data: false, special_categories: false,
  affects_customers: false, autonomy: 'advisory',
}
type Form = typeof EMPTY

function payload(f: Form) {
  return {
    ...f,
    department: f.department || null,
    owner_id: f.owner_id || null,
    vendor_id: f.deployment === 'vendor' && f.vendor_id ? f.vendor_id : null,
    annex_area: f.annex_area || null,
    model_name: f.model_name || null,
    model_version: f.model_version || null,
  }
}

export default function Intake() {
  const { t } = useTranslation()
  const nav = useNavigate()
  const { data: me } = useMe()
  const { data: catalog } = useCatalog()
  const { data: people } = usePeople()
  const vendors = useQuery({ queryKey: ['vendors'], queryFn: () => api.get<Vendor[]>('/v1/vendors'), retry: false })
  const [step, setStep] = useState(1)
  const [f, setF] = useState<Form>(EMPTY)
  const [preview, setPreview] = useState<Classification | null>(null)
  const submit = useAction(() => api.post<{ id: string }>('/v1/intake', payload(f)))

  // Klasyfikacja na bieżąco (reguły po stronie serwera)
  useEffect(() => {
    // Odpowiedź na starsze dane formularza nie nadpisuje nowszej (wolne zapytanie po szybkiej zmianie)
    let current = true
    const h = setTimeout(() => {
      api.post<Classification>('/v1/intake/preview', payload({ ...f, name: f.name || 'draft' }))
        .then((r) => { if (current) setPreview(r) })
        .catch(() => { if (current) setPreview(null) })
    }, 250)
    return () => { current = false; clearTimeout(h) }
  }, [f])

  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((x) => ({ ...x, [k]: v }))
  const toggle = (k: 'prohibited' | 'art6_exemptions', v: string) =>
    setF((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }))
  const check = (k: keyof Form, label: string, hint?: string) => (
    <label className="check choice">
      <input type="checkbox" checked={Boolean(f[k])} onChange={(e) => set(k, e.target.checked as never)} />
      <span>{label}{hint && <span className="muted small" style={{ display: 'block' }}>{hint}</span>}</span>
    </label>
  )
  const owners = people?.filter((p) => p.role === 'business_owner' || p.id === me?.id) ?? []
  const canNext = step !== 1 || f.name.trim().length >= 3

  return (
    <>
      <PageHead title={t('intake.title')} lead={t('intake.lead')} />
      <p className="notice small">{t('intake.pathHint')}</p>
      <ol className="stepper" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
        {[1, 2, 3, 4].map((n) => (
          <li key={n} className={`step ${n < step ? 'done' : n === step ? 'current' : ''}`}>
            <strong>{n}. {t(`intake.step${n}`)}</strong>
          </li>
        ))}
      </ol>
      <div className="grid grid-side">
        <Card>
          <div className="stack">
            {step === 1 && <>
              <Field label={t('intake.name')} htmlFor="i-name" hint={t('intake.nameHint')}>
                <input id="i-name" type="text" value={f.name} onChange={(e) => set('name', e.target.value)} autoFocus />
              </Field>
              <Field label={t('intake.purpose')} htmlFor="i-purpose" hint={t('intake.purposeHint')}>
                <textarea id="i-purpose" value={f.purpose} onChange={(e) => set('purpose', e.target.value)} />
              </Field>
              <div className="grid grid-2">
                <Field label={t('system.department')} htmlFor="i-dept"><input id="i-dept" type="text" value={f.department} onChange={(e) => set('department', e.target.value)} /></Field>
                <Field label={t('intake.owner')} htmlFor="i-owner">
                  <select id="i-owner" value={f.owner_id} onChange={(e) => set('owner_id', e.target.value)}>
                    <option value="">{t('intake.ownerMe')}</option>
                    {owners.filter((p) => p.id !== me?.id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                </Field>
              </div>
              <div className="grid grid-2">
                <Field label={t('system.deployment')} htmlFor="i-dep">
                  <select id="i-dep" value={f.deployment} onChange={(e) => set('deployment', e.target.value)}>
                    <option value="vendor">{t('enum.deployment.vendor')}</option>
                    <option value="internal">{t('enum.deployment.internal')}</option>
                  </select>
                </Field>
                {f.deployment === 'vendor' && (
                  <Field label={t('intake.vendor')} htmlFor="i-vendor" hint={vendors.error ? t('intake.vendorHidden') : undefined}>
                    <select id="i-vendor" value={f.vendor_id} onChange={(e) => set('vendor_id', e.target.value)}>
                      <option value="">{t('intake.vendorUnknown')}</option>
                      {vendors.data?.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
                    </select>
                  </Field>
                )}
              </div>
              <div className="grid grid-2">
                <Field label={t('intake.modelName')} htmlFor="i-model"><input id="i-model" type="text" value={f.model_name} onChange={(e) => set('model_name', e.target.value)} /></Field>
                <Field label={t('intake.modelVersion')} htmlFor="i-ver"><input id="i-ver" type="text" value={f.model_version} onChange={(e) => set('model_version', e.target.value)} /></Field>
              </div>
              <label className="check choice">
                <input type="checkbox" checked={!f.is_ai} onChange={(e) => set('is_ai', !e.target.checked)} />
                <span>{t('intake.notAi')}<span className="muted small" style={{ display: 'block' }}>{t('intake.notAiHint')}</span></span>
              </label>
            </>}

            {step === 2 && <>
              <h2>{t('intake.areaTitle')}</h2>
              <p className="muted small">{t('intake.areaLead')}</p>
              <div className="choice-list">
                <label className="check choice"><input type="radio" name="area" checked={!f.annex_area} onChange={() => set('annex_area', '')} /><span>{t('intake.areaNone')}</span></label>
                {catalog?.annex_areas.map((a) => (
                  <label key={a} className="check choice"><input type="radio" name="area" checked={f.annex_area === a} onChange={() => set('annex_area', a)} /><span>{t(`annex.${a}`)}</span></label>
                ))}
              </div>
              {f.annex_area && <>
                {check('profiling', t('intake.profiling'), t('intake.profilingHint'))}
                <h3>{t('intake.exemptionsTitle')}</h3>
                <p className="muted small">{t('intake.exemptionsLead')}</p>
                <div className="choice-list">
                  {catalog?.art6_exemptions.map((e) => (
                    <label key={e} className="check choice"><input type="checkbox" checked={f.art6_exemptions.includes(e)} onChange={() => toggle('art6_exemptions', e)} /><span>{t(`exemption.${e}`)}</span></label>
                  ))}
                </div>
              </>}
              <h2 style={{ marginTop: 8 }}>{t('intake.prohibitedTitle')}</h2>
              <p className="muted small">{t('intake.prohibitedLead')}</p>
              <div className="choice-list">
                {catalog?.prohibited.map((p) => (
                  <label key={p} className="check choice"><input type="checkbox" checked={f.prohibited.includes(p)} onChange={() => toggle('prohibited', p)} /><span>{t(`prohibited.${p}`)}</span></label>
                ))}
              </div>
            </>}

            {step === 3 && <>
              <h2>{t('intake.peopleTitle')}</h2>
              <div className="choice-list">
                {check('interacts_with_people', t('intake.interacts'), t('intake.interactsHint'))}
                {check('generates_content', t('intake.generates'), t('intake.generatesHint'))}
                {check('affects_customers', t('intake.affects'), t('intake.affectsHint'))}
              </div>
              <h2>{t('intake.dataTitle')}</h2>
              <div className="choice-list">
                {check('personal_data', t('intake.personal'))}
                {check('special_categories', t('intake.special'), t('intake.specialHint'))}
              </div>
              <h2>{t('system.autonomy')}</h2>
              <div className="choice-list">
                {['advisory', 'human_in_loop', 'automated'].map((a) => (
                  <label key={a} className="check choice"><input type="radio" name="autonomy" checked={f.autonomy === a} onChange={() => set('autonomy', a)} />
                    <span>{t(`enum.autonomy.${a}`)}<span className="muted small" style={{ display: 'block' }}>{t(`intake.autonomyHint.${a}`)}</span></span>
                  </label>
                ))}
              </div>
            </>}

            {step === 4 && preview && <>
              <h2>{t('intake.summaryTitle')}</h2>
              <dl className="facts">
                <dt>{t('intake.name')}</dt><dd>{f.name}</dd>
                <dt>{t('system.classification')}</dt><dd><ClassBadge value={preview.ai_act_class} /></dd>
                <dt>{t('intake.profile')}</dt><dd>{t(`enum.profile.${preview.validation_profile}`)}</dd>
              </dl>
              <h3>{t('system.obligations', { count: preview.obligations.length })}</h3>
              <ul className="plain small">{preview.obligations.map((o) => <li key={o}>{t(`obligation.${o}`)}</li>)}</ul>
              <p className="notice small">{t('intake.preliminary')}</p>
              <p className="muted small">{t('intake.afterSubmit')}</p>
              <ErrorBox error={submit.error} />
            </>}

            <div className="row between" style={{ marginTop: 8 }}>
              <button className="btn secondary" disabled={step === 1} onClick={() => setStep(step - 1)}>{t('common.back')}</button>
              {step < 4 ? (
                <button className="btn" disabled={!canNext} onClick={() => setStep(f.is_ai ? step + 1 : 4)}>{t('common.next')}</button>
              ) : (
                <button className="btn" disabled={submit.isPending || f.name.trim().length < 3} onClick={() => submit.mutate(undefined, { onSuccess: (r) => nav(`/systems/${r.id}`, { state: { created: true } }) })}>
                  {t('intake.submit')}
                </button>
              )}
            </div>
          </div>
        </Card>
        <Card title={t('intake.liveTitle')}>
          {preview ? (
            <div className="stack small">
              <div className="row"><ClassBadge value={preview.ai_act_class} /><span className="muted">{t('intake.profile')}: {t(`enum.profile.${preview.validation_profile}`)}</span></div>
              <ul className="plain">{preview.reasons.map((r) => <li key={r}>{reasonText(t, r)}</li>)}</ul>
              {preview.warnings.map((w) => <p key={w} className="notice warn">{t(`warning.${w}`)}</p>)}
              <span className="muted">{t('intake.obligationsCount', { count: preview.obligations.length })}</span>
            </div>
          ) : <span className="muted small">{t('common.loading')}</span>}
        </Card>
      </div>
    </>
  )
}
