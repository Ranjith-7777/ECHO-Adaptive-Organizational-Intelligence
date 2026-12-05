import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AdaptiveIntelligence } from "./Adaptive";
import { ShadowObservations } from "./Shadow";
import { api } from "./api";
import type { ShadowDashboard } from "./types";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("does not load or show shadow controls when Replay reports no shadow availability", async () => {
  vi.spyOn(api, "adaptiveDashboard").mockResolvedValue({
    configuration: "original", promoted_version: null, model: null, benchmark: null,
    history: [], dataset_versions: [], connection: null, feedback: {}, candidates: { pending: 0, approved: 0 },
  });
  vi.spyOn(api, "feedback").mockResolvedValue({ can_review: false, items: [] });
  const shadow = vi.spyOn(api, "shadowDashboard");
  render(<AdaptiveIntelligence />);
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  expect(await screen.findByText("Shipping configuration")).toBeInTheDocument();
  expect(screen.queryByText("Shadow-mode observations")).not.toBeInTheDocument();
  expect(shadow).not.toHaveBeenCalled();
});

it("displays evidence and submits an explicit run only after reviewer selection", async () => {
  const quote = "Release approval depends on supplier clearance.";
  const dashboard: ShadowDashboard = {
    can_review: true, documents: [{ id: "doc-a", title: "Release record" }],
    stats: { completed: 1, failed: 0, with_disagreements: 1, median_latency_ms: 222 },
    observations: [{ id: "run-a", document_id: "doc-a", title: "Release record", cutoff: "2026-01-01T00:00:00Z",
      latency_ms: 222, shipping_version: "deterministic", candidate_sha256: "example-pin",
      status: "completed", failure: null, premises: { shipping_only: [], shadow_only: [] }, relationships: [],
      differences: [{ kind: "category", evidence: { quote, locator: "Characters 1–46" },
        shipping: ["preconditions"], shadow: ["dependencies"] }],
    }],
    corrections: [],
  };
  vi.spyOn(api, "shadowDashboard").mockResolvedValue(dashboard);
  const run = vi.spyOn(api, "observeShadow").mockResolvedValue({});
  render(<ShadowObservations refreshAdaptive={async () => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Refresh observations", hidden: true }));
  expect(await screen.findByText(quote)).toBeInTheDocument();
  expect(screen.getByText("Shipping: preconditions · Shadow: dependencies")).toBeInTheDocument();
  expect(run).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Source for shadow extraction"), { target: { value: "doc-a" } });
  fireEvent.click(screen.getByRole("button", { name: "Run shadow extraction", hidden: true }));
  await waitFor(() => expect(run).toHaveBeenCalledOnce());
  expect(run).toHaveBeenCalledWith("doc-a");
});
