import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import App from "./App";
import type { Profile } from "./types";

const profile: Profile = {
  id: "test", display_name: "Environment Reviewer", organization_name: "Test organization",
  department_name: "Engineering", mode: "google",
};

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  localStorage.removeItem("echo-theme");
  delete document.documentElement.dataset.theme;
});

it("restores a protected app fragment, updates its breadcrumb, and retains the workspace draft", () => {
  window.history.replaceState(null, "", "/#ask");
  render(<App profile={profile} />);
  expect(screen.getByRole("heading", { name: "Ask ECHO" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /^Decision Guard$/ }));
  const proposal = screen.getByRole("textbox", { name: "Architecture proposal" });
  fireEvent.change(proposal, { target: { value: "Keep this proposal draft across navigation." } });
  expect(window.location.hash).toBe("#workspace");
  fireEvent.click(screen.getByRole("button", { name: /^Ask ECHO$/ }));
  expect(window.location.hash).toBe("#ask");
  fireEvent.click(screen.getByRole("button", { name: /^Decision Guard$/ }));
  expect(screen.getByRole("textbox", { name: "Architecture proposal" })).toHaveValue("Keep this proposal draft across navigation.");
});

it("persists theme selection and exposes accessible rail controls", () => {
  const first = render(<App />);
  expect(document.documentElement.dataset.theme).toBe("dark");
  fireEvent.click(screen.getByRole("button", { name: "Switch to light theme" }));
  expect(document.documentElement.dataset.theme).toBe("light");
  fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
  first.unmount();
  render(<App />);
  expect(screen.getByRole("button", { name: "Switch to dark theme" })).toBeInTheDocument();
});
