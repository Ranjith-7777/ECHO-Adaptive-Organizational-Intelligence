export type Verdict = "BLOCK" | "VERIFY" | "PREMISE_CHANGED" | "CLEAR" | "SILENT";

export interface Citation {
  document_id: string;
  title: string;
  locator: string;
  quote: string;
}

export interface RuleCheck {
  family: "connections" | "rate_limit" | "budget";
  expression: string;
  observed: string;
  threshold?: string;
  passed: boolean | null;
}

export interface Evaluation {
  id: string;
  verdict: Verdict;
  summary: string;
  checks: RuleCheck[];
  questions: { premise_key: string; prompt: string; expected_unit?: string }[];
  citations: Citation[];
  answered_revision_id?: string;
}

export interface IntelligenceItem {
  id: string;
  mechanism: "ANTIBODY" | "REWIND" | "BUTTERFLY";
  verdict: Verdict;
  title: string;
  detail: string;
  citations: Citation[];
  affected_ids: string[];
}

export interface ReplayMetrics {
  total: number;
  true_positives: number;
  false_positives: number;
  true_negatives: number;
  false_negatives: number;
  precision: number | null;
  recall: number | null;
  false_alarm_rate: number | null;
  evaluated_at: string;
  cases: { id: string; expected_warning: boolean; verdict: Verdict; correct: boolean }[];
}

