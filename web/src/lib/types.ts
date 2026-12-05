export type Person = {
  id: string
  name: string
  role: string
  line: string | null
  capabilities: string[]
  job_title?: string | null
}

export type Me = Person & {
  email: string
  tenant: { id: string; name: string; risk_appetite: number; sector: 'bank' | 'financial' | 'other'; time_zone: string; onboarded?: boolean }
  menu: string[]
  can: Record<string, boolean>
  /** Drugi składnik: czy serwer go wymaga i jakiego użyto przy logowaniu (np. "totp") */
  mfa?: { required: boolean; used: string | null }
  /** Licencja organizacji (tylko gdy serwer ją egzekwuje): stan i daty przejść */
  license?: { status: 'active' | 'grace' | 'suspended' | 'restricted'; ends_at: string | null; grace_until: string | null; restricted_from: string | null; days_left: number | null } | null
  /** Regulamin i Umowa powierzenia (api/app/legal.py): wersje bieżące, oczekujące na akceptację i zaakceptowane */
  legal?: LegalState
}

export type LegalDoc = 'terms' | 'dpa'
export type LegalState = {
  pending: LegalDoc[]
  current: Partial<Record<LegalDoc, { version: string; url_pl: string; url_en: string }>>
  accepted: Partial<Record<LegalDoc, { version: string; at: string; by: string }>>
}

export type Task = {
  kind: string
  object: 'validation' | 'finding' | 'risk' | 'system' | 'exception' | 'incident' | 'change'
  id: string
  ref: string
  title?: string
  severity?: string
  system?: { id: string; ref: string; name: string } | null
  due?: string | null
  priority: number
}

export type WeakMetric = { code: string | null; name: string | null; outcome: string; estimate: number; threshold: number; direction: string }

export type SystemBrief = {
  id: string
  ref: string
  name: string
  department: string | null
  ai_act_class: string
  lifecycle_status: string
  validation_profile: string
  next_revalidation: string | null
  classification_confirmed: boolean
  owner: Person | null
  weakest_metric?: WeakMetric | null
  open_findings?: number
}

export type Classification = { ai_act_class: string; validation_profile: string; reasons: string[]; obligations: string[]; warnings: string[] }

export type SystemDetail = SystemBrief & {
  purpose: string
  deployment: string
  model_name: string | null
  model_version: string | null
  autonomy: string
  personal_data: boolean
  special_categories: boolean
  affects_customers: boolean
  annex_area: string | null
  classification: Classification
  classification_confirmed_by: Person | null
  classification_confirmed_at: string | null
  vendor: { id: string; name: string } | null
  relations: { kind: string; person: Person | null }[]
  validations: { id: string; ref: string; status: string; verdict: string | null; kind: string; created_at: string }[]
  risks: { id: string; ref: string; title: string; res_l: number; res_i: number; status: string }[]
  version: number
  edit_mode: 'full' | 'business' | 'technical' | null
  can_confirm_classification: boolean
  can_create_validation: boolean
  frozen_by: string | null
  can_retire: boolean
  retired_reason: string | null
  retired_at: string | null
  retired_by: Person | null
}

export type Contract = {
  id: string
  reference: string
  service: string
  start_date: string | null
  end_date: string | null
  days_left: number | null
  notice_days: number | null
  has_exit_strategy: boolean
  has_ai_clauses: boolean
  annual_cost: number | null
  currency: string
}

export type Vendor = {
  id: string
  name: string
  country: string | null
  ict_service: string | null
  criticality: string
  dora_register: boolean
  contact_email: string | null
  notes: string | null
  contracts: Contract[]
  nearest_end: string | null
  nearest_days_left: number | null
  systems: { id: string; ref: string; name: string; ai_act_class: string }[]
}

export type Control = { name: string; status: 'existing' | 'planned'; evidence?: string | null }

export type Risk = {
  id: string
  ref: string
  title: string
  description: string
  category: string
  source_ref: string | null
  system: { id: string; ref: string; name: string; ai_act_class: string } | null
  owner: Person | null
  inherent: [number, number]
  current: [number, number]
  residual: [number, number]
  treatment: string
  status: string
  controls: Control[]
  accepted_by: Person | null
  accepted_at: string | null
  acceptance_until: string | null
  acceptance_requested_by: Person | null
  assessed_by: Person | null
  alerts: string[]
  version: number
  appetite?: number
  can?: { edit: boolean; assess: boolean; request_acceptance: boolean; accept: boolean }
}

export type ValidationBrief = {
  id: string
  ref: string
  kind: string
  profile: string
  status: string
  step: number
  verdict: string | null
  system: { id: string; ref: string; name: string; ai_act_class: string } | null
  lead: Person | null
  due_date: string | null
  created_at: string
  closed_at: string | null
}

export type MetricResult = { n: number; successes: number; estimate: number; ci_low: number; ci_high: number; outcome: string; underpowered: boolean }

export type PlanMetric = {
  id: string
  template_code: string | null
  custom_name: string | null
  card: string
  kind: string
  method: string
  direction: 'higher' | 'lower' | 'zero'
  dataset: string | null
  threshold?: number
  n_planned?: number
  result?: MetricResult
}

export type Finding = {
  id: string
  ref: string
  title: string
  description: string
  severity: string
  status: string
  owner: Person | null
  due_date: string | null
  remediation: string | null
  metric_id: string | null
}

export type ValidationDetail = ValidationBrief & {
  verdict_note: string | null
  confidence: number
  plan_hash: string | null
  system: { id: string; ref: string; name: string; ai_act_class: string; lifecycle_status: string; validation_profile: string }
  thresholds_visible: boolean
  results_visible: boolean
  metrics: PlanMetric[]
  suggested_verdict: string | null
  signatures: { kind: string; person: Person | null; signed_at: string; payload_hash: string }[]
  /** Cofnięcia do poprawy; uzasadnienie cofnięcia werdyktu jest null, dopóki osoba nie widzi wyników */
  returns: { stage: 'plan' | 'verdict'; person: Person | null; at: string; reason: string | null }[]
  runs: { id: string; source: string; by: Person | null; created_at: string; note: string | null }[]
  findings: Finding[]
  can: Record<string, boolean>
  blocked_reasons: string[]
}

export type MetricTemplate = { code: string; card: string; direction: 'higher' | 'lower' | 'zero'; threshold: number; method: string; n: number }

export type Catalog = {
  annex_areas: string[]
  prohibited: string[]
  art6_exemptions: string[]
  ai_act_classes: string[]
  lifecycle: string[]
  trust_cards: string[]
  metric_templates: MetricTemplate[]
  card_questions: Record<string, string>
  ai_act_deadline: string
}

export type ExceptionDecision = { slot: 'risk' | 'security'; decision: 'approve' | 'reject'; person: Person | null; comment: string | null; decided_at: string }

export type PolicyException = {
  id: string
  ref: string
  kind: 'block_deviation' | 'requirement_deviation'
  title: string
  status: string
  system: { id: string; ref: string; name: string; ai_act_class: string }
  validation: { id: string; ref: string; verdict: string | null } | null
  requested_by: Person | null
  created_at: string
  valid_until: string
  days_left: number
  revalidation_required: boolean
  needs_committee: boolean
  decisions: ExceptionDecision[]
  justification?: string
  conditions?: string[]
  closed_by?: Person | null
  closed_note?: string | null
  max_days?: number
  can?: { decide_slots: ('risk' | 'security')[]; revoke: boolean }
}

export type SampleSource = 'integration' | 'manual' | 'simulation' | 'legacy'
export type SeriesPoint = { day: string; estimate: number; ci_low: number; ci_high: number; outcome: string; source: SampleSource }

export type Monitor = {
  id: string
  kind: 'online_eval' | 'drift' | 'canary'
  template_code: string | null
  name: string
  direction: 'higher' | 'lower' | 'zero'
  threshold: number
  sample_rate: number | null
  active: boolean
  system: { id: string; ref: string; name: string; ai_act_class: string }
  status: string | null
  last: { day: string; n: number; estimate: number; ci_low: number; ci_high: number; source: SampleSource } | null
  breaches_7d: number
  series: SeriesPoint[]
  sources_30d: Record<SampleSource, number>
  open_incident: { id: string; ref: string } | null
  can: { configure: boolean; feed_manual: boolean }
}

export type IntegrationKey = {
  id: string
  name: string
  prefix: string
  system: { id: string; ref: string; name: string } | null
  created_at: string
  created_by: Person | null
  last_used_at: string | null
  revoked_at: string | null
}

/** Wynik sprawdzenia łańcucha skrótów razem z kotwicami zapisanymi poza bazą. */
export type ChainCheck = {
  valid: boolean
  chain_valid: boolean
  checked: number
  broken_at: number | null
  anchors: {
    count: number
    latest: { last: number; at: string } | null
    unanchored: number | null
    problems: { code: string; last?: number | null }[]
  }
}

export type IncidentClass = {
  regime: 'gdpr' | 'dora' | 'ai_act'
  outcome: string
  variant: string | null
  rationale: string | null
  classified_by: Person | null
  classified_at: string | null
  notified_at: string | null
  deadline: string | null
  clock: 'none' | 'running' | 'overdue' | 'met' | 'late' | 'stopped'
  hours_left: number | null
}

export type ChecklistItem = { text: string; done: boolean; key?: boolean }

export type Incident = {
  id: string
  ref: string
  title: string
  severity: string
  status: string
  system: { id: string; ref: string; name: string; ai_act_class: string }
  detected_at: string
  lead: Person | null
  classifications: IncidentClass[]
  nearest: IncidentClass | null
  freeze_system: boolean
  what_happened?: string
  actions_taken?: string
  next_steps?: string
  affected_people?: number | null
  data_categories?: string | null
  source?: string
  aware_at?: string
  checklist?: ChecklistItem[]
  root_cause?: string | null
  vendor_notified_at?: string | null
  reported_by?: Person | null
  closed_by?: Person | null
  closed_at?: string | null
  closing_note?: string | null
  version?: number
  monitor?: { id: string; name: string } | null
  can?: { edit: boolean; classify: string[]; close: boolean }
}

export type ChangeGate = { gate: 'G0' | 'G1' | 'G2' | 'G3'; status: string; decided_by: Person | null; decided_at: string | null; note: string | null }

export type SystemChange = {
  id: string
  ref: string
  title: string
  source: 'request' | 'vendor' | 'emergency'
  status: string
  system: { id: string; ref: string; name: string; ai_act_class: string }
  components_changed: string[]
  significance: string | null
  requested_by: Person | null
  created_at: string
  gates: ChangeGate[]
  description?: string
  proposed?: Record<string, string>
  answers?: Record<string, boolean> | null
  answered_by?: Person | null
  suggested_significance?: string | null
  significance_rationale?: string | null
  classified_by?: Person | null
  business_accepted_by?: Person | null
  business_accepted_at?: string | null
  deployed_by?: Person | null
  deployed_at?: string | null
  closed_note?: string | null
  from_bom?: { version: string; components: Record<string, string>; hash: string } | null
  to_bom?: { version: string; hash: string } | null
  incident?: { id: string; ref: string; status: string } | null
  frozen_by?: string | null
  approvals?: { slot: 'security' | 'compliance'; person: Person | null; comment: string | null; approved_at: string }[]
  needs_business_acceptance?: boolean
  can?: { answer: boolean; classify: boolean; accept: boolean; gates: string[]; approve_sod12: string[]; deploy: boolean; reject: boolean }
}

export type BomVersion = { version: string; components: Record<string, string>; hash: string; created_at: string; created_by: Person | null; change_id: string | null }
