import type { Evaluation, IntelligenceItem, ReplayMetrics } from "./types";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body || `Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  evaluate: (text: string) => request<Evaluation>("/api/guard/evaluate", {
    method: "POST",
    body: JSON.stringify({ project: "Atlas", service: "checkout-api", environment: "production", text }),
  }),
  answer: (evaluationId: string, value: number) => request<Evaluation>(`/api/guard/evaluations/${evaluationId}/answer`, {
    method: "POST",
    body: JSON.stringify({
      key: "db.max_connections",
      value,
      unit: "connections",
      effective_at: new Date().toISOString(),
      evidence: {
        document_id: `user_capacity_${Date.now()}`,
        title: "User-provided capacity evidence",
        locator: "Guard verification answer",
        quote: `The current production database connection ceiling is ${value}.`,
      },
    }),
  }),
  ask: (question: string) => request<{ answer: string; citations: Evaluation["citations"]; follow_ups: string[]; abstained: boolean }>("/api/ask", {
    method: "POST",
    body: JSON.stringify({ question }),
  }),
  ingest: (payload: Record<string, unknown>) => request<{ extracted_premises: unknown[]; intelligence: IntelligenceItem[]; flagged_new_registry_keys: string[] }>("/api/documents/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  }),
  intelligence: () => request<IntelligenceItem[]>("/api/intelligence"),
  replay: () => request<ReplayMetrics>("/api/replay/run", { method: "POST" }),
};

