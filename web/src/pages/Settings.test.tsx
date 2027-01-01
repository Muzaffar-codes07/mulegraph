import { MemoryRouter } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { setAuthToken } from "../api/client";
import { App } from "../App";

function renderApp(initialEntries: string[]) {
  return render(
    <MantineProvider>
      <MemoryRouter initialEntries={initialEntries}>
        <App />
      </MemoryRouter>
    </MantineProvider>,
  );
}

afterEach(() => {
  setAuthToken(null);
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

test("admin switches active level and sees 404 error when level is not loaded", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  const fetchMock = vi.fn<(input: string, init?: RequestInit) => Promise<unknown>>(
    async (input) => {
      const url = new URL(input);
    if (url.pathname === "/auth/login") {
      return {
        ok: true,
        json: async () => ({
          access_token: "admin-jwt",
          role: "admin",
          name: "Admin",
        }),
      };
    }
    if (url.pathname === "/health") {
      return { ok: true, json: async () => ({ status: "ok", level: 3 }) };
    }
    if (url.pathname === "/alerts") {
      return {
        ok: true,
        json: async () => ({ day: 34, at: "2026-07-04T00:00:00", items: [] }),
      };
    }
    if (url.pathname === "/admin/level") {
      const levelCallCount = fetchMock.mock.calls.filter(([u]) =>
        String(u).endsWith("/admin/level"),
      ).length;
      if (levelCallCount === 1) {
        return { ok: true, json: async () => ({ level: 5 }) };
      }
      return {
        ok: false,
        status: 404,
        json: async () => ({ detail: "Level 2 is not loaded" }),
      };
    }
      throw new Error(`Unexpected fetch: ${url.pathname}`);
    },
  );
  vi.stubGlobal("fetch", fetchMock);

  renderApp(["/settings"]);
  fireEvent.change(screen.getByLabelText(/Username/i), { target: { value: "admin" } });
  fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: "admin123" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  const select = (await screen.findByLabelText("Difficulty level")) as HTMLSelectElement;
  expect(select.options).toHaveLength(5);

  fireEvent.change(select, { target: { value: "5" } });
  fireEvent.click(screen.getByRole("button", { name: "Switch level" }));

  expect(await screen.findByText("Active dataset switched to level 5.")).toBeTruthy();

  const levelCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/admin/level"));
  expect(levelCall).toBeTruthy();
  const [, init] = levelCall as [string, RequestInit];
  expect(init.method).toBe("POST");
  expect(init.body).toBe(JSON.stringify({ level: 5 }));
  expect(new Headers(init.headers).get("Authorization")).toBe("Bearer admin-jwt");

  // Switching to an unloaded level surfaces the backend 404 detail.
  fireEvent.change(select, { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "Switch level" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Level 2 is not loaded");
});

test("admin must confirm before resetting cases", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  const fetchMock = vi.fn<(input: string, init?: RequestInit) => Promise<unknown>>(
    async (input) => {
      const url = new URL(input);
    if (url.pathname === "/auth/login") {
      return {
        ok: true,
        json: async () => ({
          access_token: "admin-jwt",
          role: "admin",
          name: "Admin",
        }),
      };
    }
    if (url.pathname === "/health") {
      return { ok: true, json: async () => ({ status: "ok", level: 3 }) };
    }
    if (url.pathname === "/admin/reset") {
      return { ok: true, json: async () => ({ cases_deleted: 3 }) };
    }
      throw new Error(`Unexpected fetch: ${url.pathname}`);
    },
  );
  vi.stubGlobal("fetch", fetchMock);

  renderApp(["/settings"]);
  fireEvent.change(screen.getByLabelText(/Username/i), { target: { value: "admin" } });
  fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: "admin123" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  const resetBtn = await screen.findByRole("button", { name: "Reset cases" });
  fireEvent.click(resetBtn);

  expect(await screen.findByText("Confirm case reset")).toBeTruthy();
  expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/admin/reset"))).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => {
    expect(screen.queryByText("Confirm case reset")).toBeNull();
  });
  expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/admin/reset"))).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "Reset cases" }));
  fireEvent.click(await screen.findByRole("button", { name: "Confirm reset" }));

  expect(
    await screen.findByText("Reset complete: 3 cases cleared; audit history kept."),
  ).toBeTruthy();
  const resetCall = fetchMock.mock.calls.find(([u]) => String(u).endsWith("/admin/reset"));
  expect(resetCall).toBeTruthy();
  expect((resetCall?.[1] as RequestInit).method).toBe("POST");
});

test("investigator cannot open Settings page", async () => {
  renderApp(["/settings"]);

  fireEvent.click(screen.getByRole("button", { name: "Priya (Investigator)" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByText("Admin Access Required")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Switch level" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Reset cases" })).toBeNull();
});
