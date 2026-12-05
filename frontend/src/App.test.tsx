import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { AlertFeedback } from "./Adaptive";

const fetchMock = vi.fn<typeof fetch>();
const citation = {
  document_id: "doc_uploaded",
  title: "Database incident",
  locator: "Capacity report, paragraph 2",
  quote: "The database supports 100 concurrent connections.",
};
const verification = {
  id: "eval_original",
  verdict: "VERIFY",
  summary: "A current premise needs evidence.",
  checks: [{ family: "connections", expression: "demand <= ceiling", observed: "6 x 25 = 150", threshold: null, passed: null }],
  citations: [{ ...citation, document_id: "doc_history", title: "Orion history", quote: "Scaling exhausted the pool." }],
  questions: [{ premise_key: "db.max_connections", prompt: "What is the current connection ceiling?", expected_unit: "connections" }],
};
const blocked = {
  ...verification,
  id: "eval_updated",
  verdict: "BLOCK",
  summary: "The server found a capacity violation.",
  checks: [{ ...verification.checks[0], threshold: "100 connections", passed: false }],
  citations: [citation],
  questions: [],
};
const changed = {
  ...blocked,
  id: "eval_corrected",
  verdict: "PREMISE_CHANGED",
  summary: "The current scoped premise changed and all checks pass.",
  checks: [{ ...verification.checks[0], threshold: "500 connections", passed: true }],
};

function reply(body: unknown, status = 200) {
  return Response.json(body, { status });
}

function change(label: string, value: string) {
  fireEvent.change(screen.getByRole("textbox", { name: label }), { target: { value } });
}

function click(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

function expectRequest(path: string, payload: unknown) {
  const [url, init] = fetchMock.mock.lastCall!;
  expect(new URL(String(url), "http://localhost").pathname).toBe(path);
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual(payload);
}

function fillMetadata() {
  change("Title", citation.title);
  change("Project", "Atlas");
  change("Team", "platform");
  fireEvent.change(screen.getByLabelText("Document date"), { target: { value: "2026-12-01" } });
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ECHO shell", () => {
  it("submits a useful mark to the alert feedback API and shows pending review", async () => {
    fetchMock.mockResolvedValueOnce(reply({ id: "feedback-fixture", status: "pending" }));
    render(<AlertFeedback item={{ id: "fixture-alert", mechanism: "BRIDGE", title: "Fixture",
      detail: "Fixture detail", citations: [], affected_ids: [] }} />);
    fireEvent.click(screen.getByText("Give feedback"));
    change("Explanation", "The cited solution matches this case.");
    click("Submit feedback");
    expect(await screen.findByRole("status")).toHaveTextContent("Feedback saved · pending");
    const [url, options] = fetchMock.mock.lastCall!;
    expect(String(url)).toContain("/api/intelligence/fixture-alert/feedback");
    expect(JSON.parse(String(options?.body))).toEqual({
      kind: "useful", explanation: "The cited solution matches this case.",
    });
  });

  it("shows the decision workspace and closed navigation", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Decision workspace" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask ECHO" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replay" })).toBeInTheDocument();
  });

  it("opens the recorded Adaption comparison independently of Guard Replay", async () => {
    const original = { examples: 15, schema_valid_rows: 10, critical_evidence: { f1: 0.32 },
      canonical_premise: { f1: 0.50 }, median_latency_ms: 1200, evidence_by_mechanism: {} };
    fetchMock.mockResolvedValueOnce(reply({
      dataset_id: "fixture-dataset", run_id: "fixture-run", status: "succeeded", configuration: ["Fixture mapping"],
      baseline: original, enhanced: { ...original, schema_valid_rows: 13, critical_evidence: { f1: 0.46 } },
    }));
    render(<App />);
    click("Replay");
    expect(await screen.findByRole("table", { name: /Same local model and holdout/ })).toBeInTheDocument();
    expect(screen.getByText("32.0%")).toBeVisible();
    expect(screen.getByText("46.0%")).toBeVisible();
    expect(screen.getByText("13/15")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain("/api/replay/adaption");
  });
});

describe("Guard verification", () => {
  it("shows the backend brief beside a separate Guard verdict with evidence and paths", async () => {
    fetchMock.mockResolvedValueOnce(reply({
      ...verification, verdict: "SILENT", questions: [], checks: [],
      intelligence: ["ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT"].map((mechanism) => ({
        id: mechanism, mechanism, severity: "review", title: `${mechanism} fixture`,
        detail: "Server explanation", citations: [{ ...citation, department: "Engineering" }],
        applicability: ["Verify shared storage"], recommendation: "Review the source",
        dependency_paths: mechanism === "BUTTERFLY" ? [["Capacity", "Rollout"]] : [],
      })),
    }));
    render(<App />);
    click("Check organizational memory");
    expect(await screen.findByLabelText("Proposal intelligence")).toBeInTheDocument();
    for (const mechanism of ["ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT"]) {
      expect(screen.getByRole("heading", { name: `${mechanism} fixture` })).toBeVisible();
    }
    expect(screen.getByText("Dependency paths")).toBeInTheDocument();
    expect(screen.getByText("Capacity → Rollout")).toBeInTheDocument();
  });

  it("validates and submits real source details, then renders the server's updated verdict", async () => {
    fetchMock.mockResolvedValueOnce(reply(verification))
      .mockResolvedValueOnce(reply({ detail: "Answer does not match an open premise question" }, 422))
      .mockResolvedValueOnce(reply(blocked))
      .mockResolvedValueOnce(reply(changed));
    render(<App />);
    change("Project", "Apollo");
    change("Service", "checkout-v2");
    change("Environment", "staging");
    change("Architecture proposal", "Scale to 6 replicas with 25 connections per replica.");
    click("Check organizational memory");

    expect(await screen.findByText("Verify first")).toBeInTheDocument();
    expect(screen.getByText("6 x 25 = 150")).toBeInTheDocument();
    expect(screen.getByText(/Scaling exhausted the pool/)).toBeInTheDocument();
    expectRequest("/api/guard/evaluate", {
      project: "Apollo", service: "checkout-v2", environment: "staging",
      text: "Scale to 6 replicas with 25 connections per replica.",
    });

    const answer = screen.getByRole("spinbutton", { name: "Answer (connections)" });
    expect(answer).toHaveValue(null);
    click("Submit answer");
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a non-negative whole number");
    fireEvent.change(answer, { target: { value: "100" } });
    change("Source title", citation.title);
    click("Submit answer");
    expect(screen.getByRole("alert")).toHaveTextContent("Enter the source ID");
    expect(fetchMock).toHaveBeenCalledTimes(1);

    change("Source ID", citation.document_id);
    change("Source title", citation.title);
    change("Source location", citation.locator);
    change("Source excerpt", citation.quote);
    click("Submit answer");
    expect(await screen.findByRole("alert")).toHaveTextContent("Answer does not match an open premise question");
    click("Submit answer");
    expect(await screen.findByText("Block")).toBeInTheDocument();
    expect(screen.getByText("limit 100 connections")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit answer" })).toBeInTheDocument();
    expectRequest("/api/guard/evaluations/eval_original/answer", {
      key: "db.max_connections", value: 100, unit: "connections", evidence: citation,
    });

    fireEvent.change(screen.getByRole("spinbutton", { name: "Answer (connections)" }), { target: { value: "500" } });
    fireEvent.change(screen.getByLabelText("Effective date (optional)"), { target: { value: "2026-04-03" } });
    change("Source ID", "atlas-correction");
    change("Source title", "Atlas corrected capacity report");
    change("Source location", "Capacity correction");
    change("Source excerpt", "Atlas database ceiling is 500 connections.");
    click("Submit answer");
    expect(await screen.findByText("Premise changed")).toBeInTheDocument();
    expect(screen.getByText("limit 500 connections")).toBeInTheDocument();
    expectRequest("/api/guard/evaluations/eval_original/answer", {
      key: "db.max_connections", value: 500, unit: "connections", effective_at: "2026-04-03T00:00:00.000Z",
      evidence: { document_id: "atlas-correction", title: "Atlas corrected capacity report", locator: "Capacity correction", quote: "Atlas database ceiling is 500 connections." },
    });

    change("Service", "billing");
    expect(screen.queryByText("Block")).not.toBeInTheDocument();
    expect(screen.getByText("No verdict for the current draft")).toBeInTheDocument();
  });

  it("discards a pending evaluation when the draft is edited", async () => {
    let finish!: (response: Response) => void;
    fetchMock.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    render(<App />);
    click("Check organizational memory");
    change("Architecture proposal", "Change footer links and update the copyright.");
    await act(async () => finish(reply(verification)));
    expect(screen.queryByText("Verify first")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check organizational memory" })).toBeEnabled();
  });
});

describe("Memory ingestion", () => {
  const metadata = { title: citation.title, project: "Atlas", team: "platform", doc_date: "2026-12-01T00:00:00.000Z", doc_type: "postmortem" };
  const extraction = {
    document: { ...metadata, id: citation.document_id, content: citation.quote },
    extracted_premises: [{ id: "prem_1", key: "db.max_connections", operator: "eq", value: 100, unit: "connections",
      scope: { service: "checkout-api", environment: "production" }, evidence: citation }],
    intelligence: [],
    flagged_new_registry_keys: ["infra.pool_size"],
  };

  it("ingests pasted text and sends the exact returned evidence from the selected source", async () => {
    fetchMock.mockResolvedValueOnce(reply(verification)).mockResolvedValueOnce(reply([]))
      .mockResolvedValueOnce(reply(extraction)).mockResolvedValueOnce(reply(blocked));
    render(<App />);
    click("Check organizational memory");
    await screen.findByText("Verify first");
    click("Memory");
    fillMetadata();
    change("Service (optional)", "checkout-api");
    change("Environment (optional)", "production");
    change("Postmortem text", citation.quote);
    click("Ingest and analyze");
    expect(await screen.findByText("db.max_connections")).toBeInTheDocument();
    expect(screen.getByText(/The database supports 100 concurrent connections/, { selector: "blockquote" })).toBeVisible();
    expect(screen.getByText(/infra.pool_size/)).toBeVisible();
    expectRequest("/api/documents/ingest", { ...metadata, service: "checkout-api", environment: "production", content: citation.quote });

    click("Decision Guard");
    fireEvent.change(screen.getByRole("combobox", { name: "Evidence source" }), { target: { value: "prem_1" } });
    click("Submit answer");
    expect(await screen.findByText("Block")).toBeInTheDocument();
    expectRequest("/api/guard/evaluations/eval_original/answer", {
      key: "db.max_connections", value: 100, unit: "connections", evidence: citation,
    });
  });

  it("reads a plain-text file and shows an API validation error before a successful retry", async () => {
    fetchMock.mockResolvedValueOnce(reply([]))
      .mockResolvedValueOnce(reply({ detail: [{ loc: ["body", "content"], msg: "Invalid document" }] }, 422))
      .mockResolvedValueOnce(reply({ ...extraction, extracted_premises: [] }));
    render(<App />);
    click("Memory");
    click("Ingest and analyze");
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a title, project, team, and valid document date");
    fillMetadata();
    const file = new File([citation.quote], "incident.txt", { type: "text/plain" });
    // jsdom's File does not implement Blob.text().
    Object.defineProperty(file, "text", { value: async () => citation.quote });
    fireEvent.change(screen.getByLabelText("Or choose a plain-text file"), { target: { files: [file] } });
    click("Ingest and analyze");
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("content: Invalid document"));
    expectRequest("/api/documents/ingest", { ...metadata, content: citation.quote });
    click("Ingest and analyze");
    expect(await screen.findByText("The server returned no extracted premises.")).toBeVisible();
  });
});

