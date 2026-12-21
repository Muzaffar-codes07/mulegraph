import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { setAuthToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { AlertsPage } from "./Alerts";
import { PlaceholderPage } from "./PlaceholderPage";

function renderAlerts() {
  setAuthToken("mock-jwt-priya-investigator");
  return render(
    <MantineProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={["/alerts"]}>
          <Routes>
            <Route path="/alerts" element={<AlertsPage />} />
            <Route
              path="/accounts/:id"
              element={
                <PlaceholderPage
                  title="Account Investigation"
                  description="Account details"
                  ticket="B08"
                  owner="Bhanu"
                />
              }
            />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </MantineProvider>,
  );
}

afterEach(() => {
  setAuthToken(null);
});

test("renders all 50 mock alert rows for Day 34 MuleGraph", async () => {
  renderAlerts();

  expect(await screen.findByText("A010482")).toBeTruthy();
  const rows = screen.getAllByTestId(/^alert-row-/);
  expect(rows).toHaveLength(50);

  expect(screen.getByText("Top 50 new accounts for Day 34 · Snapshot 2026-07-04 23:00 IST")).toBeTruthy();
  expect(screen.getByText("0.97")).toBeTruthy();
  expect(screen.getByText("A015884")).toBeTruthy();
  expect(screen.getByText("0.54")).toBeTruthy();
});

test("filters rows by status and search text", async () => {
  renderAlerts();
  await screen.findByText("A010482");

  fireEvent.click(screen.getByRole("radio", { name: "Frozen" }));
  await waitFor(() => {
    expect(screen.getAllByTestId(/^alert-row-/)).toHaveLength(3);
  });
  expect(screen.getByText("A015520")).toBeTruthy();

  fireEvent.click(screen.getByRole("radio", { name: "All" }));
  await waitFor(() => {
    expect(screen.getAllByTestId(/^alert-row-/)).toHaveLength(50);
  });

  const search = screen.getByLabelText("Search alerts");
  fireEvent.change(search, { target: { value: "A007731" } });
  expect(screen.getAllByTestId(/^alert-row-/)).toHaveLength(1);
  expect(screen.getByText("A007731")).toBeTruthy();
});

test("switches model and updates the queue", async () => {
  renderAlerts();
  await screen.findByText("A010482");

  const modelInput = screen.getByRole("textbox", { name: "Model" });
  fireEvent.click(modelInput);
  fireEvent.click(await screen.findByText("Rules baseline"));

  expect(
    await screen.findByText(
      "Triggered all 4 rules (R1-R4): dormant 140d, ≥5 new senders, 94% pass-through in 22m, round fan-out",
    ),
  ).toBeTruthy();
  expect(screen.getAllByTestId(/^alert-row-/)).toHaveLength(50);
});

test("clicking an alert row navigates to the account view", async () => {
  renderAlerts();
  const row = await screen.findByTestId("alert-row-A010482");
  fireEvent.click(row);

  expect(await screen.findByText("Account Investigation — A010482")).toBeTruthy();
});
