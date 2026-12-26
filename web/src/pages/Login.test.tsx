import { MemoryRouter } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { getAuthToken, setAuthToken } from "../api/client";
import { App } from "../App";

function renderApp(initialEntries: string[] = ["/login"]) {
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

test("logs in as investigator on mock data and keeps token in memory", async () => {
  renderApp(["/login"]);

  fireEvent.click(screen.getByRole("button", { name: "Priya (Investigator)" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByRole("heading", { name: "Alerts" })).toBeTruthy();
  expect(screen.getByText("Priya")).toBeTruthy();
  expect(screen.getByText("Investigator")).toBeTruthy();
  expect(getAuthToken()).toBe("mock-jwt-priya-investigator");

  fireEvent.click(screen.getByRole("button", { name: "Logout" }));
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
  expect(getAuthToken()).toBeNull();
});

test("logs in as admin on mock data", async () => {
  renderApp(["/login"]);

  fireEvent.click(screen.getByRole("button", { name: "Admin" }));
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect(await screen.findByRole("heading", { name: "Alerts" })).toBeTruthy();
  expect(screen.getByText("Admin", { selector: "span" })).toBeTruthy();
  expect(getAuthToken()).toBe("mock-jwt-admin");
});

test("shows an error alert on invalid credentials", async () => {
  renderApp(["/login"]);

  fireEvent.change(screen.getByLabelText(/^Username/i), { target: { value: "priya" } });
  fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: "wrong" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Invalid username or password.");
  expect(getAuthToken()).toBeNull();
});
