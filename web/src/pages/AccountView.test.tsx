import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { AccountPage } from "./Account";

function renderPage() {
  return render(
    <MantineProvider>
      <MemoryRouter initialEntries={["/accounts/A010482"]}>
        <Routes>
          <Route path="/accounts/:id" element={<AccountPage />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

test("shows the profile with money in rupees", () => {
  renderPage();
  expect(screen.getByText("Account A010482")).toBeTruthy();
  const profile = screen.getByTestId("account-profile");
  expect(within(profile).getByText("₹27,000")).toBeTruthy();
  expect(within(profile).getByText("0.97")).toBeTruthy();
});

test("lists the recent payments", () => {
  renderPage();
  expect(screen.getAllByTestId("payment-row")).toHaveLength(10);
  expect(screen.getByText("CASH_C")).toBeTruthy();
});

test("shows why it was flagged, with the negative reason apart", () => {
  renderPage();
  const against = screen.getByTestId("reasons-against");
  expect(within(against).getByText("No payments between midnight and 5 am")).toBeTruthy();
  expect(within(screen.getByTestId("reasons-for")).getAllByText(/./).length).toBeGreaterThan(0);
});

test("has no freeze buttons yet", () => {
  renderPage();
  expect(screen.queryByRole("button", { name: /freeze/i })).toBeNull();
});