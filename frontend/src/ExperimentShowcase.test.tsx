import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import training from "../../backend/app/data/echo_adapt_run.json";
import comparison from "../../backend/app/data/echo_adapt_comparison.json";
import examples from "../../backend/app/data/echo_adapt_examples.json";
import { ExperimentShowcase } from "./ExperimentShowcase";

afterEach(cleanup);

it("shows verified headline figures and switches the recorded chart and case", () => {
  render(<ExperimentShowcase data={{
    configuration: "disabled provider", promoted_version: null, model: null, benchmark: null,
    history: [], connection: null, dataset_versions: [], feedback: {}, candidates: { pending: 0, approved: 0 },
    training, training_comparison: comparison, recorded_extractions: examples.cases,
  }} />);
  expect(screen.getByText("+89.98 pp")).toBeVisible();
  expect(screen.getByText("44.34%")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Metric"), { target: { value: "3" } });
  expect(screen.getByText("15.29 s")).toBeVisible();
  expect(screen.getByText("8.51 s")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Example"), { target: { value: "2" } });
  expect(screen.getByText("{}")).toBeVisible();
  expect(screen.getByText(/neither estimate is approved/)).toBeVisible();
});
