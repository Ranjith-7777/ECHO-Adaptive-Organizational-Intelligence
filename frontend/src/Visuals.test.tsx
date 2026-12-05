import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MechanismSpectrum, RelationshipMap } from "./Visuals";
import type { MemoryRelationships } from "./types";

it("opens only the evidence for the selected documented dependency", () => {
  const data: MemoryRelationships = {
    experiences: [], premises: [], alternatives: [], butterfly_paths: [["Capacity", "Pilot", "Launch"]],
    edges: [
      { source: "a", source_label: "Capacity", target: "b", target_label: "Pilot",
        citation: { document_id: "cap", title: "Capacity review", locator: "1", quote: "Capacity gates the pilot." } },
      { source: "b", source_label: "Pilot", target: "c", target_label: "Launch",
        citation: { document_id: "pilot", title: "Pilot plan", locator: "2", quote: "The launch follows the pilot." } },
      { source: "d", source_label: "Budget", target: "e", target_label: "Contract",
        citation: { document_id: "budget", title: "Funding decision", locator: "3", quote: "Funding is a contract prerequisite." } },
    ],
  };
  render(<RelationshipMap data={data} />);
  expect(screen.getByText("Capacity review")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Inspect dependency at Launch" }));
  expect(screen.getByText("Pilot plan")).toBeInTheDocument();
  expect(screen.queryByText("Capacity review")).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole("combobox", { name: "Dependency path" }), { target: { value: "1" } });
  expect(screen.getByText("Funding decision")).toBeInTheDocument();
  expect(screen.queryByText("Pilot plan")).not.toBeInTheDocument();
});

it("uses authorized finding counts and forwards the mechanism selection", () => {
  const select = vi.fn();
  render(<MechanismSpectrum active="All" onSelect={select} findings={[
    { id: "b", mechanism: "BRIDGE", title: "Bridge", detail: "", citations: [], affected_ids: [] },
  ]} />);
  const bridge = screen.getByRole("button", { name: "Bridge" });
  expect(bridge).toHaveTextContent("1");
  expect(screen.getByRole("button", { name: "Rewind" })).toHaveTextContent("0");
  fireEvent.click(bridge);
  expect(select).toHaveBeenCalledWith("BRIDGE");
});
