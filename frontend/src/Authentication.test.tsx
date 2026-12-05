import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Authentication from "./Authentication";

const profile = {
  id: "engineering-test", display_name: "Engineering Test", email: "example@example.invalid",
  organization_name: "Nexus Technologies", department_name: "Engineering", mode: "google",
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("gates the workspace when no session is available", async () => {
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(
    url.endsWith("/config") ? Response.json({ demo_enabled: false, google_client_id: null })
      : Response.json({ detail: "Sign in to access ECHO" }, { status: 401 }),
  )));
  render(<Authentication />);
  expect(await screen.findByText("Ask your ECHO administrator to configure Google Sign-In.")).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Decision workspace" })).not.toBeInTheDocument();
});

it("restores department identity, loads the real directory response and clears the workspace on logout", async () => {
  const request = vi.fn((url: string, _init?: RequestInit) => {
    if (url.endsWith("/config")) return Promise.resolve(Response.json({ demo_enabled: false, google_client_id: null }));
    if (url.endsWith("/me")) return Promise.resolve(Response.json(profile));
    if (url.endsWith("/members")) return Promise.resolve(Response.json([{ ...profile, department_id: "engineering" }]));
    if (url.endsWith("/organization")) return Promise.resolve(Response.json({
      name: "Nexus Technologies", departments: [{ id: "engineering", name: "Engineering", description: "Systems design" }],
    }));
    if (url.includes("/documents?")) return Promise.resolve(Response.json([]));
    if (url.endsWith("/intelligence")) return Promise.resolve(Response.json([]));
    if (url.endsWith("/memory/relationships")) return Promise.resolve(Response.json({ edges: [], premises: [], alternatives: [], experiences: [], butterfly_paths: [] }));
    if (url.endsWith("/replay/adaptive")) return Promise.resolve(Response.json({ benchmark: null }));
    return Promise.resolve(Response.json({ signed_out: true }));
  });
  vi.stubGlobal("fetch", request);
  render(<Authentication />);
  expect(await screen.findByRole("heading", { name: "Organization overview" })).toBeInTheDocument();
  expect(screen.getAllByText("Engineering", { exact: true }).length).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("button", { name: "Organization overview" }));
  expect(await screen.findByText("Systems design")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Decision Guard" }));
  expect(screen.getByRole("heading", { name: "Decision workspace" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByRole("heading", { name: "Sign in to ECHO" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Decision workspace" })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledWith(expect.stringMatching(/\/logout$/), expect.objectContaining({
    method: "POST", credentials: "include",
  }));
});
