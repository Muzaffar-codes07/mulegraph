import { MemoryRouter } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { setAuthToken } from "./api/client";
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
});

test("redirects unauthenticated visitors from /alerts to /login", async () => {
  renderApp(["/alerts"]);
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
});

test("hides Settings from investigators and blocks direct /settings access", async () => {
  renderApp(["/settings"]);

  fireEvent.click(screen.getByRole("button", { name: "Priya (Investigator)" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByText("Admin Access Required")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
});

test("allows admin to access Settings and shows API status", async () => {
  renderApp(["/login"]);

  fireEvent.click(screen.getByRole("button", { name: "Admin" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByText("Daily Alert Queue")).toBeTruthy();
  expect(await screen.findByText("API Ready")).toBeTruthy();

  fireEvent.click(screen.getByRole("link", { name: "Settings" }));
  expect(await screen.findByText("Demo Settings")).toBeTruthy();
});
