export type Accent = 'lavender' | 'sage' | 'blue' | 'clay' | 'gold' | 'neutral';

export interface Health {
  status: string;
  name: string;
  tagline: string;
  version: string;
  components: number;
  operators: number;
  latent_roles: number;
  goals: string[];
  runs_stored: number;
  benchmark_available: boolean;
  frontend_built: boolean;
}

export interface Port {
  name: string;
  type: string;
  description?: string;
  role?: string;
  requires?: string[];
  provides?: string[];
  qualities?: string[];
}

export interface LatentRole {
  id: string;
  name: string;
  summary: string;
  guarantee: string;
  rationale: string;
  assumptions: string[];
  contribution: string;
}

export interface ComponentSpec {
  id: string;
  name: string;
  family: string;
  stage: string;
  summary: string;
  inputs: Port[];
  outputs: Port[];
  effects: string[];
  contribution: string;
  preconditions: string[];
  postconditions: string[];
  constraints: string[];
  side_effects: string[];
  cost_units: number;
  latency_ms: number;
  reliability: number;
  permissions: string[];
  failure_modes: string[];
  verification: string[];
  determinism: string;
  params: Record<string, unknown>;
  tags: string[];
  latent_roles: (LatentRole & { op_key?: string; inputs?: Port[]; outputs?: Port[] })[];
}

export interface Operator {
  key: string;
  component_id: string;
  component_name: string;
  mode: string;
  is_latent: boolean;
  title: string;
  summary: string;
  family: string;
  stage: string;
  inputs: Port[];
  outputs: Port[];
  effects: string[];
  contribution: string;
  assumptions: string[];
  params: Record<string, unknown>;
  cost_units: number;
  latency_ms: number;
  guarantee: string;
  rationale: string;
}

export interface CatalogEdge {
  id: string;
  source: string;
  target: string;
  kind: 'surface' | 'latent';
  from_lane: 'surface' | 'latent';
  to_lane: 'surface' | 'latent';
  from_role_id: string | null;
  to_role_id: string | null;
  from_port: string;
  to_port: string;
  type: string;
  quality: 'satisfied' | 'unspecified';
  requires: string[];
  provides: string[];
  compatibility?: {
    dimensions: Record<string, string>;
    note: string;
  };
}

export interface LatentCard {
  component_id: string;
  component_name: string;
  family: string;
  role: LatentRole;
}

export interface Catalog {
  stats: {
    components: number;
    operators: number;
    surface_operators: number;
    latent_roles: number;
    latent_operators: number;
    type_edges: number;
    surface_edges: number;
    latent_edges: number;
    families: Record<string, number>;
    stages: Record<string, number>;
  };
  family_order: string[];
  stage_order: string[];
  stage_labels: Record<string, string>;
  components: ComponentSpec[];
  operators: Operator[];
  edges: CatalogEdge[];
  latent_roles: LatentCard[];
}

export interface SuiteInfo {
  total: number;
  passed: number;
  pass_rate: number;
  fully_passed: boolean;
}

export interface GoalSummary {
  id: string;
  title: string;
  short_title: string;
  family: string;
  question: string;
  summary: string;
  formal_statement: string;
  stakes: string;
  expected_class: string;
  accent: Accent;
  keywords: string[];
  example_prompts: string[];
  inputs: { key: string; type: string; qualities: string[] }[];
  outputs: { key: string; type: string; qualities: string[] }[];
  suite_counts: Record<string, number>;
  has_manual_reference: boolean;
}

export interface GoalSuggestion {
  goal_id: string;
  title: string;
  short_title: string;
  family: string;
  question: string;
  example_prompts: string[];
  expected_class: string;
  accent: Accent;
}

export interface GoalMatch {
  goal_id: string | null;
  status: 'matched' | 'unsupported' | string;
  score: number;
  confidence: number;
  matched_terms: string[];
  runner_up: string | null;
  runner_up_score: number;
  message: string;
  suggestions: GoalSuggestion[];
}

export interface StageInfo {
  id: string;
  title: string;
  status: 'pending' | 'running' | 'done' | 'error' | 'skipped';
  message: string;
  duration_ms: number;
  details?: Record<string, unknown>;
}

export interface LogEntry {
  seq: number;
  t_ms: number;
  stage: string;
  text: string;
  kind: string;
}

export interface PlanNodeSpec {
  id: string;
  component_id: string;
  mode: string;
  op_key: string;
  inputs: Record<string, string>;
  params: Record<string, unknown>;
}

export interface PlanSpec {
  nodes: PlanNodeSpec[];
  outputs: Record<string, string>;
}

export interface ProofCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface CaseDetail {
  case_id: string;
  suite: string;
  title: string;
  passed: boolean;
  execution_ok: boolean;
  checks: ProofCheck[];
  metrics: Record<string, unknown>;
  counterexamples: string[];
  execution_ms?: number;
  output_hashes?: Record<string, string>;
  context?: Record<string, unknown> | null;
  note?: string;
}

export interface FailureInfo {
  case_id: string;
  suite: string;
  execution_ok?: boolean;
  failed_checks?: string[];
  counterexamples: string[];
  metrics?: Record<string, unknown>;
}

export interface CandidateNode {
  id: string;
  component_id: string;
  op_key: string;
  mode: string;
  is_latent: boolean;
  title: string;
  summary: string;
  family: string;
  stage: string;
  inputs: Record<string, string>;
  params: Record<string, unknown>;
  input_ports: { name: string; type: string }[];
  output_ports: { name: string; type: string }[];
  guarantee?: string;
  rationale?: string;
  contribution?: string;
  latent_role_id?: string | null;
  latent_role_name?: string | null;
}

export interface Candidate {
  digest: string;
  label: string;
  rank: number;
  sequence: string[];
  node_count: number;
  latent_ops: string[];
  uses_latent: boolean;
  verified: boolean;
  passed: number;
  total: number;
  pass_rate: number;
  suites: Record<string, SuiteInfo>;
  failures: FailureInfo[];
  first_failure: FailureInfo | null;
  plan: PlanSpec;
  outputs: Record<string, unknown>;
  nodes: CandidateNode[];
  assumptions: { node_id: string; op_key: string; kind: string; text: string }[];
  cases: CaseDetail[];
  wall_ms: number;
  worker_peak_rss_bytes?: number | null;
  pre_score: number;
  cost_units: number;
  latency_estimate_ms: number;
  sandbox?: Record<string, unknown>;
  science?: CandidateScience;
}

export interface CertificateCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface Certificate {
  classification: string;
  claim: string;
  checks: CertificateCheck[];
  all_passed: boolean;
  verified_plan?: {
    digest: string;
    sequence: string[];
    node_count: number;
    latent_ops: string[];
    uses_latent: boolean;
    signature: string;
  } | null;
  latent_contributions?: {
    node_id: string;
    op_key: string;
    component_id: string;
    component_name: string;
    latent_role_id: string;
    title: string;
    summary: string;
    guarantee: string;
    rationale: string;
    contribution: string;
    assumptions: string[];
  }[];
  emergence?: Record<string, unknown>;
  counts?: Record<string, unknown>;
  search?: Record<string, unknown>;
  scope_note?: string;
}

export interface AblationTest {
  component_id: string;
  node_ids: string[];
  op_keys: string[];
  used_as: string;
  removed_component: string;
  candidates_found: number;
  verified_found: number;
  verified_sequences: string[][];
  essential: boolean;
  outcome: string;
  rejected: unknown[];
  search?: Record<string, unknown>;
}

export interface AblationInfo {
  primary_plan_digest: string;
  components_tested: number;
  all_essential: boolean;
  essential_components: string[];
  redundant_components: string[];
  tests: AblationTest[];
  search_ms_total?: number;
  replacement_plans_evaluated?: number;
}

export interface SingletonInfo {
  checked: boolean;
  operators_indexed: number;
  candidates_found: number;
  candidates_evaluated: number;
  verified: number;
  verified_sequences: string[][];
  tested: unknown[];
  pass: boolean;
  search?: Record<string, unknown>;
}

export interface SurfaceClosureInfo {
  checked: boolean;
  include_latent: boolean;
  candidates_found: number;
  candidates_evaluated: number;
  verified: number;
  verified_sequences: string[][];
  verified_plans?: unknown[];
  evaluated?: {
    digest: string;
    label: string;
    sequence: string[];
    node_count: number;
    latent_ops: string[];
    uses_latent: boolean;
    verified: boolean;
    passed: number;
    total: number;
    pass_rate: number;
    suites: Record<string, SuiteInfo>;
    first_failure?: FailureInfo | null;
    cases?: CaseDetail[];
  }[];
  pass: boolean;
  search?: Record<string, unknown>;
}

export interface ReproducibilityInfo {
  reproducible: boolean;
  fresh_worker: boolean;
  original_worker_pid: number;
  rerun_worker_pid: number;
  cases_compared: number;
  mismatches: unknown[];
  rerun_passed: number;
  rerun_total: number;
  wall_ms: number;
  worker?: Record<string, unknown>;
  case_hashes: {
    case_id: string;
    suite: string;
    first: Record<string, string>;
    rerun: Record<string, string>;
    identical: boolean;
  }[];
  algorithm?: string;
}

export interface ValidatorMutant {
  name: string;
  expected_pass: boolean;
  actual_pass: boolean;
  agreement: boolean;
  failed_checks: string[];
  first_counterexample: string | null;
}

export interface ValidatorAuditInfo {
  cases_tested: number;
  mutants_tested: number;
  mutants_rejected: number;
  detection_rate: number;
  clean_controls: number;
  clean_controls_passed: number;
  all_correct: boolean;
  disagreements: unknown[];
  records: {
    case_id: string;
    suite: string;
    mutants: ValidatorMutant[];
  }[];
}

export interface CounterfactualInfo {
  excluded_components: string[];
  classification: string;
  reason: string;
  candidates_found: number;
  verified: number;
  candidates?: {
    label: string;
    digest: string;
    sequence: string[];
    node_count: number;
    verified: boolean;
    passed: number;
    total: number;
    failures?: FailureInfo[];
  }[];
}

export interface RunRecord {
  id: string;
  created_at: string;
  completed_at?: string;
  request: string;
  goal_id: string;
  goal_title: string;
  goal_short_title: string;
  family: string;
  accent: Accent;
  mode: 'discovery' | 'counterfactual';
  excluded_components: string[];
  status: string;
  classification: string;
  goal: GoalSummary;
  stages: StageInfo[];
  logs: LogEntry[];
  search: Record<string, unknown>;
  candidates: Candidate[];
  verified_candidate: string | null;
  proof: {
    digest: string;
    label: string;
    verified: boolean;
    summary: Record<string, unknown>;
    cases: CaseDetail[];
    node_count: number;
    latent_ops: string[];
    wall_ms: number;
  } | null;
  validator_audit: ValidatorAuditInfo | null;
  reproducibility: ReproducibilityInfo | null;
  ablation: AblationInfo | null;
  singleton: SingletonInfo | null;
  surface_closure: SurfaceClosureInfo | null;
  certificate: Certificate;
  counterfactual: CounterfactualInfo | null;
  artifact_preview: {
    case_id: string;
    title: string;
    outputs: Record<string, unknown>;
    execution_ms?: number;
  } | null;
  sandbox: {
    isolation: string;
    input_boundary: string;
    guards: string[];
    limits: Record<string, unknown>;
    python: string;
    platform: string;
  };
  environment: Record<string, unknown>;
  timings: Record<string, number>;
  error: string | null;
  include_latent?: boolean;
  counterfactual_kind?: string | null;
  interpretation?: Interpretation;
  dna?: DiscoveryDNA;
  evidence_profile?: EvidenceProfile;
  hypotheses?: Record<string, unknown>[];
  hypothesis_summary?: Record<string, unknown>;
  refinement?: Record<string, unknown> | null;
  certificate_verification?: Record<string, unknown> | null;
  generalisation?: Record<string, unknown> | null;
  observability?: Record<string, unknown> | null;
}

export interface RunSummary {
  id: string;
  created_at: string;
  goal_id: string;
  goal_short_title: string;
  family: string;
  accent: Accent;
  request: string;
  mode: string;
  excluded_components: string[];
  classification: string;
  candidates: number;
  verified: number;
  all_passed: boolean;
  total_ms: number;
}

export interface MethodPayload {
  tagline: string;
  definition: string;
  not_claimed: string[];
  pipeline: { id: string; title: string; text: string }[];
  classification: Record<string, string>;
  references: { title: string; venue: string; url: string }[];
  evidence_levels?: Record<string, string>;
  reasoning_separation?: Record<string, string>;
  studio_features?: string[];
}

export interface BenchmarkRow {
  method: string;
  goal_id: string;
  goal_title: string;
  goal_short_title: string;
  goal_family: string;
  available: boolean;
  verified: boolean;
  visible_only_success: boolean;
  classification: string | null;
  certified: boolean;
  candidates_proposed: number;
  valid_plans: number;
  invalid_plans: number;
  verified_plans: number;
  tests_passed: number;
  tests_total: number;
  pass_rate: number;
  suite_counts: Record<string, number>;
  suites: Record<string, { passed: number; total: number }>;
  search_ms: number | null;
  execution_ms: number | null;
  total_ms: number;
  states_expanded: number | null;
  llm_ms: number | null;
  llm_tokens: number | null;
  peak_rss_bytes: number | null;
  uses_latent: boolean;
  failures: string[];
  notes: string;
  details: Record<string, any>;
  raw_file?: string;
  wall_ms_runner?: number;
}

export interface BenchmarkAggregate {
  method: string;
  name: string;
  kind: string;
  short: string;
  description: string;
  boundary: string;
  available: boolean;
  unavailable_goals: string[];
  goals_total: number;
  goals_attempted: number;
  goals_verified: number;
  verified_goal_ids: string[];
  visible_only_success_goals: string[];
  false_positive_declarations: number;
  candidates_proposed: number;
  valid_plans: number;
  invalid_plans: number;
  verified_plans: number;
  tests_passed: number;
  tests_total: number;
  pass_rate: number;
  certified_goals: number;
  certified_latent: number;
  certified_composed: number;
  no_viable_capability: number;
  no_certificate: boolean;
  avg_search_ms: number | null;
  sum_search_ms: number;
  sum_execution_ms: number;
  sum_total_ms: number;
  states_expanded: number;
  peak_rss_bytes: number | null;
  llm_ms: number | null;
  llm_tokens: number | null;
  validator_mutants_tested?: number | null;
  validator_mutants_rejected?: number | null;
  validator_detection_rate?: number | null;
  validator_controls_passed?: number | null;
  validator_controls?: number | null;
  reproducible_goals?: number | null;
  all_essential_goals?: number | null;
  single_component_solves?: number | null;
  emergence_certified_goals?: number;
}

export interface BenchmarkData {
  available: boolean;
  message?: string;
  schema?: string;
  generated_at?: string;
  started_at?: string;
  runner_wall_s?: number;
  notes?: string;
  mori_version?: string;
  environment?: {
    mori_version: string;
    python: string;
    platform: string;
    machine: string;
    processor: string;
    cpu_count: number;
    packages: Record<string, string>;
    ollama: {
      host: string;
      configured_model: string;
      num_ctx: number;
      available: boolean;
      reason: string;
      model_info: Record<string, any> | null;
      installed_models: string[];
    };
  };
  goals?: GoalSummary[];
  methods?: { id: string; name: string; kind: string; short: string; description: string; boundary: string }[];
  aggregate?: BenchmarkAggregate[];
  rows?: BenchmarkRow[];
  raw_files?: { method: string; goal_id: string; file: string }[];
  methodology?: Record<string, any>;
  report_markdown_available?: boolean;
}

/* ---------------------------------------------------------------------------
   Discovery Studio: interpretation, science, evidence, DNA, replay
   --------------------------------------------------------------------------- */

export interface Requirement {
  id: string;
  title: string;
  plain: string;
  technical: string;
  kind: 'input' | 'output' | 'constraint' | 'oracle' | string;
  checks: string[];
  node_hints: string[];
  port?: string | null;
  status: string;
  status_label: string;
  evidence: string;
  linked_nodes: string[];
  failed_checks: string[];
  checks_seen: string[];
  checks_passed: number;
}

export interface RequirementEdge {
  from: string;
  to: string;
  label: string;
}

export interface Interpretation {
  provider: string;
  disclaimer: string;
  original_goal: string;
  goal_id: string;
  goal_title: string;
  goal_short_title: string;
  family: string;
  accent: Accent;
  matched_contract: {
    id: string;
    title: string;
    question: string;
    summary: string;
    formal_statement: string;
    expected_class: string;
    confidence: number | null;
    matched_terms: string[];
    status: string;
  };
  interpretation: {
    plain: string;
    technical: string;
    success_means: string;
    boundaries: string[];
  };
  inputs: { key: string; type: string; qualities: string[]; title: string; plain: string }[];
  outputs: { key: string; type: string; qualities: string[]; title: string; plain: string }[];
  requirements: Requirement[];
  requirement_edges: RequirementEdge[];
  assumptions: string[];
  reasoning_steps: { step: string; text: string }[];
  bound_to: {
    candidate_digest?: string | null;
    candidate_label?: string | null;
    candidate_verified?: boolean;
    run_id?: string;
    classification?: string;
  } | null;
  evidence_summary: {
    candidate_label?: string | null;
    verified?: boolean;
    passed?: number;
    total?: number;
    satisfied_requirements?: number;
    total_requirements?: number;
  } | null;
}

export interface EvidenceLevel {
  id: string;
  label: string;
  active: boolean;
  definition: string;
  evidence: string;
}

export interface EvidenceProfile {
  summary: string;
  classification: string;
  levels: EvidenceLevel[];
  note: string;
}

export interface CandidateScience {
  hypothesis: string;
  expected_behavior: string;
  required_assumptions: { node_id: string; op_key: string; kind: string; text: string }[];
  predicted: {
    uses_latent: boolean;
    latent_ops: string[];
    planner_pre_score: number;
    estimated_cost_units?: number;
    estimated_latency_ms?: number;
    expected_outcome: string;
    note: string;
  };
  actual: {
    verified: boolean;
    passed: number;
    total: number;
    pass_rate: number;
    suites: Record<string, SuiteInfo>;
    wall_ms: number;
  };
  test_coverage: {
    cases_total: number;
    suites: Record<string, SuiteInfo>;
    checks_total: number;
    checks_passed: number;
    counterexamples: number;
  };
  known_failure_modes: string[];
  limitations: string[];
}

export interface DnaComponent {
  node_id: string;
  component_id: string;
  name: string;
  op_key: string;
  is_latent: boolean;
  family: string;
  stage: string;
  summary: string;
  guarantee: string;
  role: string | null;
}

export interface DnaDependency {
  from: string;
  from_kind: string;
  to: string;
  to_kind: string;
  port: string;
  from_port?: string;
}

export interface DnaArc {
  tone: string;
  start_deg: number;
  sweep_deg: number;
  radius: number;
  width: number;
  opacity: number;
}

export interface DnaGlyph {
  node_id: string;
  tone: string;
  angle_deg: number;
  radius: number;
  size: number;
  latent: boolean;
}

export interface DiscoveryDNA {
  code: string;
  fingerprint: string;
  seed: string;
  goal_id: string;
  request: string;
  classification: string;
  evidence_summary: string;
  components: DnaComponent[];
  sequence: string[];
  dependencies: DnaDependency[];
  decisions: { title: string; text: string; source: string }[];
  verification: {
    all_passed: boolean;
    checks_passed: number;
    checks_total: number;
    cases_passed: number;
    cases_total: number;
    essential_components: string[];
    reproducible: boolean;
    mutants_rejected: number;
    mutants_tested: number;
  };
  palette: string[];
  arcs: DnaArc[];
  glyphs: DnaGlyph[];
  note: string;
}

export interface ReplayEvent {
  id: string;
  t_ms: number;
  phase: string;
  phase_title: string;
  kind: string;
  title: string;
  text: string;
  source: string;
  seq?: number;
  index?: number;
  detail?: string;
}

export interface ReplayPhase {
  id: string;
  title: string;
  event_count: number;
  start_ms: number;
  end_ms: number;
  status: string;
}

export interface ReplayData {
  run_id: string;
  goal_id: string;
  total_ms: number;
  events: ReplayEvent[];
  phases: ReplayPhase[];
  event_count: number;
  source: string;
}

export interface RunAnnotation {
  run_id: string;
  starred: boolean;
  note: string;
  tags: string[];
  updated_at: string | null;
}

export interface RunBrief {
  run_id: string;
  goal_id: string;
  request: string;
  created_at: string;
  mode: string;
  excluded_components: string[];
  include_latent: boolean;
}

export interface CompareRow {
  label: string;
  a: string;
  b: string;
  changed: boolean;
}

export interface CompareResult {
  a: RunBrief;
  b: RunBrief;
  rows: CompareRow[];
  only_in_a: string[];
  only_in_b: string[];
  verdict: string;
  same_classification: boolean;
  same_architecture: boolean;
  note: string;
}

export interface CounterfactualPrediction {
  tested: boolean;
  tested_scope?: string;
  fresh_experiment: boolean;
  exclude_components: string[];
  include_latent: boolean;
  prediction: {
    classification: string;
    basis: string;
    confidence: string;
  };
  recorded_evidence: Record<string, any> | null;
}

export interface CounterfactualRunResponse {
  status: string;
  run: RunRecord;
  baseline_run_id: string | null;
  comparison: CompareResult | null;
}

export interface ReproduceCheck {
  name: string;
  passed: boolean;
  detail: string;
}

export interface ReproduceResult {
  identical: boolean;
  checks: ReproduceCheck[];
  original_run_id: string;
  fresh_run_id: string;
  comparison: CompareResult;
  note: string;
}

export interface ReproduceResponse {
  original_run_id: string;
  fresh_run: RunRecord;
  comparison: ReproduceResult;
}

export interface LineageMatch {
  run_id: string;
  name: string;
  goal_id: string;
  goal_short_title: string;
  classification: string;
  accent: Accent;
  created_at: string;
  relation: string;
  kinds: string[];
  reasons: string[];
  strength: number;
  shared_components: string[];
  shared_operators: string[];
  shared_count: number;
}

export interface LineageData {
  run_id: string;
  run_name: string;
  matches: LineageMatch[];
  total: number;
  disclaimer: string;
  legend: { kind: string; label: string }[];
}

export interface AtlasArchitecture {
  sequence: string[];
  node_count: number;
  components: {
    component_id: string;
    name: string;
    family: string;
    stage: string;
    op_key: string;
    is_latent: boolean;
  }[];
  component_names: string[];
  latent_ops: string[];
  uses_latent: boolean;
  outputs: string[];
}

export interface AtlasEntry {
  id: string;
  name: string;
  description: string;
  goal_id: string;
  goal_short_title: string;
  family: string;
  accent: Accent;
  request: string;
  classification: string;
  evidence_level: string;
  evidence_profile: EvidenceProfile;
  verified: boolean;
  emergent: boolean;
  composed: boolean;
  failed: boolean;
  mode: string;
  excluded_components: string[];
  include_latent: boolean;
  counterfactual_kind: string | null;
  architecture: AtlasArchitecture;
  evidence: {
    cases_passed: number;
    cases_total: number;
    certificate_checks_passed: number;
    certificate_checks_total: number;
    certificate_all_passed: boolean;
    reproducible: boolean;
    essential_components: number;
    mutants_rejected: number;
    mutants_tested: number;
  };
  experiment_history: {
    runs_for_goal: number;
    sequence_index: number;
    total_ms: number;
  };
  limitations: string[];
  created_at: string;
  completed_at: string;
  dna_code: string;
  starred: boolean;
  note: string;
  tags: string[];
}

export interface AtlasStats {
  total: number;
  verified: number;
  emergent: number;
  composed: number;
  failed: number;
  starred: number;
  goals: number;
  components_reused: number;
}

export interface AtlasResponse {
  entries: AtlasEntry[];
  stats: AtlasStats;
  total: number;
  filtered: number;
}

export interface ComponentRef {
  id: string;
  name: string;
  family: string;
  stage: string;
  summary: string;
}

export interface ConnectionHypothesis {
  id: string;
  kind: string;
  status: string;
  label: string;
  title: string;
  source: ComponentRef;
  target: ComponentRef;
  intermediate: {
    kind: string;
    name: string;
    role_id: string | null;
    component: ComponentRef;
  } | null;
  why: string;
  complementarity: string;
  intermediate_transformation: string;
  conditions: string[];
  test_suggestion: string;
  evidence: string;
}

export interface ConnectionsResponse {
  hypotheses: ConnectionHypothesis[];
  total: number;
  method: string;
  disclaimer: string;
  catalog_stats: Catalog['stats'];
}

export interface ArchiveEntry {
  id: string;
  run_id: string;
  kind: string;
  title: string;
  goal_id: string;
  goal_short_title: string;
  accent: Accent;
  request: string;
  created_at: string;
  attempted: string;
  why_failed: string;
  assumption_violated: string | null;
  constraint_violated: string | null;
  counterexample: string | null;
  failed_checks: string[];
  next_steps: string[];
  evidence: {
    passed?: number;
    total?: number;
    suites?: Record<string, SuiteInfo>;
    uses_latent?: boolean;
    classification?: string;
    [key: string]: any;
  };
}

export interface FailedArchiveResponse {
  entries: ArchiveEntry[];
  total: number;
  by_kind: Record<string, number>;
  note: string;
}

export interface ChallengeStep {
  done: boolean;
  label: string;
  hint: string;
  run_id: string | null;
}

export interface Challenge {
  id: string;
  title: string;
  difficulty: 'Beginner' | 'Intermediate' | 'Advanced' | string;
  goal_id: string;
  goal_short_title: string;
  question: string;
  prompt: string;
  learn: string;
  constraints: string[];
  available_components: {
    components: number;
    operators: number;
    latent_roles: number;
    note: string;
  };
  steps: ChallengeStep[];
  progress: { done: number; total: number; completed: boolean };
  best_run_id: string | null;
  solution_hint: string;
  possible_solution: { summary: string; verification_steps: string[] };
  start: { goal_id: string; exclude_components: string[]; include_latent: boolean };
  estimated_minutes: number;
}

export interface ChallengesResponse {
  challenges: Challenge[];
  completed_count: number;
  total: number;
  note: string;
}

export interface LaunchSpec {
  nonce: number;
  goalId?: string;
  prompt?: string;
  exclude?: string[];
  includeLatent?: boolean;
  maxCandidates?: number;
  requestLabel?: string;
  autoStart?: boolean;
  challengeId?: string;
}

export interface CertificateReport {
  schema: string;
  identifier: Record<string, any>;
  verification_status: Record<string, any>;
  architecture: Record<string, any>;
  methodology: Record<string, any>;
  literature_and_scope: Record<string, any>;
  disclaimer: string;
  [key: string]: any;
}
