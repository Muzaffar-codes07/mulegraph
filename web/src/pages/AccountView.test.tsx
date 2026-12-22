import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { setAuthToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { AccountPage } from "./Account";

const sigmaHandlers: Record<string, (payload: { node: string }) => void> = {};

vi.mock("sigma", () => {
  class MockSigma {
    on(event: string, handler: (payload: { node: string }) => void) {
      sigmaHandlers[event] = handler;
    }
    getCamera() {
      return {
        zoomIn: vi.fn(),
        zoomOut: vi.fn(),
        reset: vi.fn(),
      };
    }
    kill() {}
  }

  return {
    default: MockSigma,
    DEFAULT_STYLES: {
      nodes: {},
      edges: {},
    },
  };
});

function renderAccount(initialPath = "/accounts/A010482") {
  setAuthToken("mock-jwt-priya-investigator");
  return render(
    <MantineProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route path="/accounts/:id" element={<AccountPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </MantineProvider>,
  );
}

afterEach(() => {
  setAuthToken(null);
  for (const key of Object.keys(sigmaHandlers)) {
    delete sigmaHandlers[key];
  }
});

test("renders account profile, 110-node graph summary, reasons, payments, and audit", async () => {
  renderAccount("/accounts/A010482");

  expect(await screen.findByText("Bank C")).toBeTruthy();
  expect(screen.getByText("Student")).toBeTruthy();
  expect(screen.getByTestId("account-balance").textContent).toBe("₹1,920");
  expect(screen.getByText("0.97")).toBeTruthy();
  expect(screen.getByTestId("graph-node-count").textContent).toBe("110 nodes · 113 flows");

  expect(
    screen.getByText(
      "Received ₹48,000 from 9 new senders in 3 hours, then sent 96% out within 20 minutes",
    ),
  ).toBeTruthy();
  expect(screen.getByText("Recent Payments")).toBeTruthy();
  expect(screen.getByText("₹18,000")).toBeTruthy();
  expect(screen.getByText("ALERT_CREATED")).toBeTruthy();
});

test("clicking a counterparty or graph node navigates to that account", async () => {
  renderAccount("/accounts/A010482");
  await screen.findByText("Bank C");

  fireEvent.click(screen.getByRole("link", { name: "A015520" }));
  expect(await screen.findByText("Bank F")).toBeTruthy();
  expect(screen.getByText("₹82,000")).toBeTruthy();

  // Trigger a clickNode event from Sigma to navigate to A007731
  sigmaHandlers.clickNode?.({ node: "A007731" });
  expect(await screen.findByText("Bank A")).toBeTruthy();
  expect(screen.getByText("Salaried")).toBeTruthy();
});
