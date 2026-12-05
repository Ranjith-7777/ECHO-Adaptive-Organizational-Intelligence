import type { AdaptionReplayReport, Department, EvaluateRequest, Evaluation, IngestRequest, IngestResponse, IntelligenceItem, MemoryDocument, MemoryRelationships, PremiseAnswer, Profile, ProviderStatus, ReplayMetrics } from "./types";
import type { AdaptiveDashboard, FeedbackInput, FeedbackQueue, ShadowDashboard } from "./types";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      credentials: "include",
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("Could not reach the ECHO API. Check that the backend is running and try again.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as {
      detail?: string | { loc: (string | number)[]; msg: string }[];
    } | null;
    const detail = body?.detail;
    const message = Array.isArray(detail)
      ? detail.map(({ loc, msg }) => `${loc.slice(1).join(".")}: ${msg}`).join("; ")
      : detail;
    if (response.status === 401 && !path.startsWith("/api/auth/")) {
      window.dispatchEvent(new Event("echo-session-expired"));
    }
    throw new ApiError(message || `ECHO API request failed (${response.status}).`, response.status);
  }
  return response.json() as Promise<T>;
}

export const api = {
  authConfig: () => request<{ google_client_id: string | null; demo_enabled: boolean; department_demo?: string[] }>("/api/auth/config"),
  demoLogin: (department: string) => request<Profile>(`/api/auth/demo/${encodeURIComponent(department)}`, { method: "POST" }),
  aiStatus: () => request<{ generation: ProviderStatus; embedding: ProviderStatus; semantic_index_available: boolean }>("/api/ai/status"),
  profile: () => request<Profile>("/api/auth/me"),
  challenge: () => request<{ nonce: string }>("/api/auth/google/challenge", { method: "POST" }),
  googleLogin: (credential: string) => request<Profile>("/api/auth/google", {
    method: "POST", body: JSON.stringify({ credential }),
  }),
  logout: () => request<{ signed_out: boolean }>("/api/auth/logout", { method: "POST" }),
  organization: () => request<{ name: string; departments: Department[] }>("/api/organization"),
  members: () => request<Profile[]>("/api/organization/members"),
  documents: (view: "personal" | "department" | "organization") =>
    request<MemoryDocument[]>(`/api/documents?view=${view}`),
  document: (id: string) => request<MemoryDocument & {content: string}>(`/api/documents/${encodeURIComponent(id)}`),
  relationships: () => request<MemoryRelationships>("/api/memory/relationships"),
  evaluate: (payload: EvaluateRequest) => request<Evaluation>("/api/guard/evaluate", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  answer: (evaluationId: string, payload: PremiseAnswer) => request<Evaluation>(`/api/guard/evaluations/${encodeURIComponent(evaluationId)}/answer`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  ask: (question: string, previous_questions: string[] = [], as_of?: string) => request<{ answer: string; citations: Evaluation["citations"]; follow_ups: string[]; abstained: boolean; mode: "deterministic" | "llm"; retrieval: string }>("/api/ask", {
    method: "POST",
    body: JSON.stringify({ question, previous_questions, as_of }),
  }),
  ingest: (payload: IngestRequest) => request<IngestResponse>("/api/documents/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  intelligence: () => request<IntelligenceItem[]>("/api/intelligence"),
  replay: () => request<ReplayMetrics>("/api/replay/run", { method: "POST" }),
  adaptionReplay: () => request<AdaptionReplayReport | null>("/api/replay/adaption"),
  adaptiveDashboard: () => request<AdaptiveDashboard>("/api/replay/adaptive"),
  shadowDashboard: () => request<ShadowDashboard>("/api/shadow"),
  observeShadow: (id: string) => request<unknown>(
    "/api/shadow/documents/" + encodeURIComponent(id), { method: "POST" }),
  submitShadowCorrection: (id: string, input: unknown) => request<{ id: string }>(
    "/api/shadow/observations/" + encodeURIComponent(id) + "/corrections",
    { method: "POST", body: JSON.stringify(input) }),
  reviewShadowCorrection: (id: string, decision: "approved" | "rejected", note: string) =>
    request<{ status: string }>("/api/shadow/corrections/" + encodeURIComponent(id) + "/review",
      { method: "POST", body: JSON.stringify({ decision, note }) }),
  feedback: () => request<FeedbackQueue>("/api/feedback"),
  feedbackCandidates: () => request<unknown[]>("/api/feedback/candidates"),
  submitAlertFeedback: (id: string, payload: FeedbackInput) => request<{ id: string; status: string }>(
      "/api/intelligence/" + encodeURIComponent(id) + "/feedback", { method: "POST", body: JSON.stringify(payload) }),
  reviewFeedback: (id: string, decision: "approved" | "rejected", note: string) => request<{ status: string }>(
      "/api/feedback/" + encodeURIComponent(id) + "/review", { method: "POST", body: JSON.stringify({ decision, note }) }),
};

