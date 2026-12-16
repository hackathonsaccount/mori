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
