export type Verdict = "BLOCK" | "VERIFY" | "PREMISE_CHANGED" | "CLEAR" | "SILENT";

export interface Citation {
  document_id: string;
  title: string;
  locator: string;
  quote: string;
  department?: string | null;
}

export interface EvaluateRequest {
  project: string;
  service: string;
  environment: string;
  text: string;
}

export interface PremiseAnswer {
  key: string;
  value: number | string | boolean;
  unit: string | null;
  effective_at?: string;
  evidence?: Citation | null;
}

export interface IngestRequest {
  title: string;
  team: string;
  project: string;
  doc_date: string;
  content: string;
  doc_type: "postmortem" | "policy" | "decision" | "proposal" | "text";
  service?: string;
  environment?: string;
  resource?: string;
  share_with_provider?: boolean;
  visibility?: Visibility;
}

export type Visibility = "PRIVATE" | "DEPARTMENT" | "ORGANIZATION";

export interface Profile {
  id: string;
  display_name: string;
  email?: string;
  avatar_url?: string;
  organization_name: string;
  department_name: string;
  department_id?: string;
  role?: string;
  mode: "google" | "demo" | "department_demo";
}

export interface Department {
  id: string;
  name: string;
  description: string;
}

export interface MemoryDocument {
  id: string;
  title: string;
  project: string;
  team: string;
  visibility: Visibility;
  owner_user_id: string | null;
  source_type: string;
  doc_type: string;
  doc_date?: string;
  uploaded_at?: string;
  resource?: string | null;
  service?: string | null;
  environment?: string | null;
}

export interface PremiseRevision {
  id: string;
  key: string;
  operator: "eq" | "ne" | "lt" | "lte" | "gt" | "gte";
  value: PremiseAnswer["value"];
  unit: string | null;
  scope: { service: string | null; environment: string | null };
  evidence: Citation | null;
  valid_from?: string;
  known_at?: string;
}

export interface IngestResponse {
  document: IngestRequest & { id: string };
  extracted_premises: PremiseRevision[];
  intelligence: IntelligenceItem[];
  flagged_new_registry_keys: string[];
  mode?: "deterministic" | "llm" | "llm_cached";
}

export interface RuleCheck {
  family: "connections" | "rate_limit" | "budget";
  expression: string;
  observed: string;
  threshold: string | null;
  passed: boolean | null;
}

export interface Evaluation {
  id: string;
  verdict: Verdict;
  summary: string;
  checks: RuleCheck[];
  questions: { premise_key: string; prompt: string; expected_unit: string | null }[];
  citations: Citation[];
  answered_revision_id?: string | null;
  answer_provenance?: "user_assertion" | "verified_document" | null;
  advisory?: string | null;
  advisory_question?: string | null;
  proposed_actions?: string[];
  assumptions?: string[];
  intelligence?: IntelligenceItem[];
}

export interface ProviderStatus {
  provider: string;
  model: string | null;
  state: "configured" | "connected" | "unavailable" | "fallback";
  fallback: string;
  last_operation?: string | null;
  last_success_at?: string | null;
  latency_ms?: number | null;
  tokens?: number | null;
  successful_calls?: number;
}

export interface IntelligenceItem {
  id: string;
  mechanism: "ANTIBODY" | "REWIND" | "BUTTERFLY" | "BRIDGE" | "BLINDSPOT";
  title: string;
  detail: string;
  citations: Citation[];
  affected_ids: string[];
  severity?: "review" | "warning";
  source_department?: string | null;
  target_department?: string | null;
  premise_changes?: string[];
  applicability?: string[];
  recommendation?: string | null;
  dependency_paths?: string[][];
  created_at?: string;
  retrieval?: string | null;
  trigger_excerpt?: string | null;
}

export interface ReplayMetrics {
  total: number;
  true_positives: number;
  false_positives: number;
  true_negatives: number;
  false_negatives: number;
  precision: number | null;
  recall: number | null;
  f1?: number | null;
  verdict_accuracy?: number | null;
  median_latency_ms?: number | null;
  per_mechanism?: Record<string, { precision: number | null; recall: number | null; f1: number | null;
    true_positives: number; false_positives: number; false_negatives: number }>;
  false_alarm_rate: number | null;
  evaluated_at: string;
  cases: { id: string; expected_warning: boolean; verdict: Verdict | null; correct: boolean;
    mechanisms?: string[]; expected_mechanisms?: string[]; latency_ms?: number }[];
}

export interface MemoryRelationships {
  experiences: { id: string; project: string; problem?: string; failure_mechanism?: string;
    solution_mechanism?: string; citations: Citation[] }[];
  premises: PremiseRevision[];
  alternatives: { id: string; title: string; project: string; citation: Citation }[];
  edges: { source: string; source_label: string; target: string; target_label: string; citation: Citation }[];
  butterfly_paths: string[][];
}

export interface EvidenceScore {
  f1: number | null;
  precision?: number | null;
  recall?: number | null;
  tp?: number;
  fp?: number;
  fn?: number;
}

export interface AdaptionExtractionMetrics {
  examples: number;
  schema_valid_rows: number;
  fully_grounded_rows: number;
  median_latency_ms: number | null;
  cases_with_examples: number;
  critical_evidence: EvidenceScore;
  canonical_premise: EvidenceScore;
  evidence_by_mechanism: Record<string, { f1: number | null }>;
}

export interface AdaptionReplayReport {
  dataset_id: string;
  run_id: string;
  status: string;
  observed_dataset_rows?: number | null;
  provider_quality_status?: string | null;
  provider_quality?: { score_before?: number | null; score_after?: number | null } | null;
  credit_balance_observations?: { before: number | null; current: number };
  model?: string;
  holdout_sha256?: string;
  configuration: string[];
  validation?: {
    original_rows: number;
    adapted_rows: number;
    accepted_rows: number;
    rejected_rows: number;
    changed_accepted_targets: number;
    rejection_reasons: Record<string, number>;
  };
  baseline?: AdaptionExtractionMetrics;
  enhanced?: AdaptionExtractionMetrics;
}

export type FeedbackKind = "useful" | "irrelevant" | "incorrect_evidence" | "premise_correction" | "missing_experience" | "corrected_explanation";

export interface FeedbackInput {
  kind: FeedbackKind;
  explanation: string;
  evidence?: { document_id: string; quote: string };
  premise?: { key: string; value: number | boolean; unit: string | null; evidence_span: string };
}

export interface FeedbackQueue {
  can_review: boolean;
  items: { id: string; kind: FeedbackKind; status: "pending" | "approved" | "rejected";
    original_prediction: IntelligenceItem; correction: { explanation: string; premise?: FeedbackInput["premise"] }; evidence: Citation[] }[];
}

export interface AutoScientistTraining {
  run_id: string;
  dataset_id: string;
  model: string;
  base_model: string;
  status: string;
  completed_at: string;
  observed_at: string;
  credits_available: number;
  rows: number;
  word_counts: Record<"prompt" | "completion", { min: number; mean: number; max: number; empty: number }>;
  dataset_export?: { exact_original_pairs_match: boolean };
  global_step: number;
  best_win_rate: number | null;
  iterations_completed: number;
  max_iterations: number;
  hyperparameters: { lora_r: number; lora_alpha: number; n_epochs: number; learning_rate: number };
  checkpoint: { format: string; sha256: string; tensor_count: number; training_base: string };
  history: { step: number; loss?: number; eval_loss?: number; learning_rate?: number; grad_norm?: number }[];
}

export interface AutoScientistComparison {
  cases: number;
  batch_size: number;
  arms: Record<"base" | "adapted", {
    critical_evidence: EvidenceScore;
    canonical_premise: EvidenceScore;
    raw_schema_valid_rows: number;
    json_valid_rows: number;
    fully_grounded_rows: number;
    false_interventions: number;
    silent_cases: number;
    macro_positive_mechanism_f1: number;
    unsupported_claim_rate: number | null;
    unsupported_claims: number;
    measurable_claims: number;
    true_abstentions: number;
    negative_rows: number;
    median_latency_ms: number;
  }>;
  eger_replay?: Record<"deterministic" | "base" | "adapted", {
    total: number;
    cases: { id: string; correct: boolean; condition_verified: boolean }[];
    per_mechanism: Record<string, { f1: number | null }>;
  }>;
}

interface RecordedOutput {
  output: Record<string, unknown>;
  matched: number;
  expected: number;
  unsupported: number;
}

export interface AdaptiveDashboard {
  shadow_available?: boolean;
  training?: AutoScientistTraining | null;
  training_comparison?: AutoScientistComparison | null;
  recorded_extractions?: {
    id: string;
    mechanism: string;
    source: string;
    base: RecordedOutput;
    adapted: RecordedOutput;
  }[];
  feedback: Partial<Record<"pending" | "approved" | "rejected", number>>;
  candidates: { pending: number; approved: number };
  configuration: string;
  promoted_version: string | null;
  model: string | null;
  history: AdaptionReplayReport[];
  dataset_versions: { version: string; rows: number; status: string; dataset_id?: string | null; run_id?: string | null }[];
  connection: { http_status: number; observed_at: string; available_credits: number | null } | null;
  benchmark: { cases: number; model: string; decoding: string; arms: Record<string,
    AdaptionExtractionMetrics & { name: string; raw_schema_valid_rows: number; true_abstentions: number; negative_rows: number }
  >; frozen_candidate_sha256?: string; model_digest?: string;
    development_reference?: { critical_evidence: EvidenceScore; canonical_premise: EvidenceScore;
      positive_exact_match_coverage: number; true_abstentions: number; negative_rows: number };
    historical_15_case_comparison?: { cases: number; arms: Record<string, AdaptionExtractionMetrics & { name: string }> };
  } | null;
}

export interface ShadowObservation {
  id: string;
  title: string;
  document_id: string;
  cutoff: string;
  status: "completed" | "failed";
  failure: string | null;
  latency_ms: number;
  shipping_version: string;
  candidate_sha256: string;
  differences: { kind: string; evidence: { quote: string; locator: string }; shipping: string[]; shadow: string[] }[];
  premises: Record<"shipping_only" | "shadow_only", { key: string; value: string | number | boolean;
    unit: string | null; resource: string | null; evidence: { quote: string; locator: string } }[]>;
  relationships: { subject: string; relation: string; object: string; evidence_span: string }[];
}

export interface ShadowDashboard {
  can_review: boolean;
  documents: { id: string; title: string }[];
  observations: ShadowObservation[];
  corrections: {
    id: string; observation_id: string; field: string; quote: string; note: string;
    status: "pending" | "approved" | "rejected"; review_note?: string;
  }[];
  stats: { completed: number; failed: number; median_latency_ms: number | null; with_disagreements: number };
}

