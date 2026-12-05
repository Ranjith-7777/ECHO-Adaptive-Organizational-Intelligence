import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("ECHO shell", () => {
  it("shows the decision workspace and closed navigation", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Decision workspace" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask ECHO" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replay" })).toBeInTheDocument();
  });
});

