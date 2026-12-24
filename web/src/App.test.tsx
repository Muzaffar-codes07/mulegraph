import { MemoryRouter } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { api, ApiError, registerUnauthorizedHandler, setAuthToken } from "./api/client";
import { App } from "./App";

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
  registerUnauthorizedHandler(null);
});

test("redirects unauthenticated visitors from /alerts to /login", async () => {
  renderApp(["/alerts"]);
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
});

test("hides Settings from investigators, blocks /settings, and opens all other menu placeholders", async () => {
  renderApp(["/settings"]);

  fireEvent.click(screen.getByRole("button", { name: "Priya (Investigator)" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByText("Admin Access Required")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();

  for (const label of ["Alerts", "Complaints", "Replay", "Results"]) {
    fireEvent.click(screen.getByRole("link", { name: label }));
    expect(await screen.findByRole("heading", { name: label })).toBeTruthy();
  }
});

test("allows admin to access Settings and shows API status", async () => {
  renderApp(["/login"]);

  fireEvent.click(screen.getByRole("button", { name: "Admin" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByRole("heading", { name: "Alerts" })).toBeTruthy();
  expect(await screen.findByText("API Ready")).toBeTruthy();

  fireEvent.click(screen.getByRole("link", { name: "Settings" }));
  expect(await screen.findByRole("heading", { name: "Settings" })).toBeTruthy();
});

test("api() sends Authorization Bearer token and triggers unauthorized handler on 401", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  setAuthToken("secret-token-123");

  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: "ok", level: 3 }),
    })
    .mockResolvedValueOnce({
      ok: false,
      status: 401,
      json: async () => ({ detail: "Token expired" }),
    });
  vi.stubGlobal("fetch", fetchMock);

  const onUnauthorized = vi.fn();
  registerUnauthorizedHandler(onUnauthorized);

  const health = await api<{ status: string; level: number }>("/health");
  expect(health).toEqual({ status: "ok", level: 3 });

  const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
  expect(new Headers(init.headers).get("Authorization")).toBe("Bearer secret-token-123");

  await expect(api("/alerts")).rejects.toThrow(ApiError);
  expect(onUnauthorized).toHaveBeenCalledTimes(1);
});
