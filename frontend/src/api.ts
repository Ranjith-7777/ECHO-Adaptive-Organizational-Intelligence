import type { EvaluateRequest, Evaluation, IngestRequest, IngestResponse, IntelligenceItem, PremiseAnswer, ReplayMetrics } from "./types";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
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
    throw new Error(message || `ECHO API request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  evaluate: (payload: EvaluateRequest) => request<Evaluation>("/api/guard/evaluate", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  answer: (evaluationId: string, payload: PremiseAnswer) => request<Evaluation>(`/api/guard/evaluations/${encodeURIComponent(evaluationId)}/answer`, {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  ask: (question: string, previous_question?: string) => request<{ answer: string; citations: Evaluation["citations"]; follow_ups: string[]; abstained: boolean; mode: "deterministic" | "llm" }>("/api/ask", {
    method: "POST",
    body: JSON.stringify({ question, previous_question }),
  }),
  ingest: (payload: IngestRequest) => request<IngestResponse>("/api/documents/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  intelligence: () => request<IntelligenceItem[]>("/api/intelligence"),
  replay: () => request<ReplayMetrics>("/api/replay/run", { method: "POST" }),
};

