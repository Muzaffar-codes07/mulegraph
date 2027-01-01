import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import accountFixture from "../api/fixtures/account.json";
import graphFixture from "../api/fixtures/account_graph.json";
import { ApiError, api, fetchAccount, fetchAccountGraph } from "../api/client";
import type { AccountGraphResponse, AccountResponse } from "../api/types";
import { AccountPage } from "./Account";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, api: vi.fn(), fetchAccount: vi.fn(), fetchAccountGraph: vi.fn() };
});
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => ({
    user: { username: "u", name: "U", role: "investigator" },
    isAuthenticated: true,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}));

const ACCOUNT = accountFixture as AccountResponse;
const GRAPH = graphFixture as AccountGraphResponse;

beforeEach(() => {
  vi.mocked(api).mockReset().mockResolvedValue([]);
  vi.mocked(fetchAccount).mockReset().mockResolvedValue(ACCOUNT);
  vi.mocked(fetchAccountGraph).mockReset().mockResolvedValue(GRAPH);
});

function renderPage() {
  render(
    <MantineProvider>
      <MemoryRouter initialEntries={["/accounts/A010482"]}>
        <Routes>
          <Route path="/accounts/:id" element={<AccountPage />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

test("asks the API for the account and its 2-hop graph", async () => {
  renderPage();
  await screen.findByTestId("account-profile");
  expect(vi.mocked(fetchAccount).mock.calls[0]?.[0]).toBe("A010482");
  expect(vi.mocked(fetchAccountGraph).mock.calls[0]?.[0]).toBe("A010482");
  expect(vi.mocked(fetchAccountGraph).mock.calls[0]?.[1]).toBe(2);
});

test("shows the profile with money in rupees", async () => {
  renderPage();
  const profile = await screen.findByTestId("account-profile");
  expect(screen.getByText("Account A010482")).toBeTruthy();
  expect(within(profile).getByText("₹27,000")).toBeTruthy();
  expect(within(profile).getByText("0.97")).toBeTruthy();
});

test("lists the recent payments", async () => {
  renderPage();
  await screen.findByTestId("account-profile");
  expect(screen.getAllByTestId("payment-row")).toHaveLength(10);
  expect(screen.getByText("CASH_C")).toBeTruthy();
});

test("shows why it was flagged, with the negative reason apart", async () => {
  renderPage();
  const against = await screen.findByTestId("reasons-against");
  expect(within(against).getByText("No payments between midnight and 5 am")).toBeTruthy();
  expect(within(screen.getByTestId("reasons-for")).getAllByText(/./).length).toBeGreaterThan(0);
});

test("shows the case actions for the account", async () => {
  renderPage();
  await screen.findByTestId("account-profile");
  expect(screen.getByRole("button", { name: "Freeze" })).toBeTruthy();
  expect(vi.mocked(api).mock.calls[0]?.[0]).toBe("/cases/A010482/audit");
});

test("an account with no score and no reasons says so", async () => {
  vi.mocked(fetchAccount).mockResolvedValue({
    ...ACCOUNT,
    score: 0,
    reasons: [],
    recent_payments: [],
  });
  renderPage();
  const profile = await screen.findByTestId("account-profile");
  expect(within(profile).getByText("Not scored")).toBeTruthy();
  expect(screen.getByTestId("no-reasons")).toBeTruthy();
  expect(screen.getByText("No payments yet.")).toBeTruthy();
});

test("a graph with only the centre account still renders", async () => {
  const centre = GRAPH.nodes.filter((n) => n.center);
  vi.mocked(fetchAccountGraph).mockResolvedValue({ nodes: centre, edges: [] });
  renderPage();
  await screen.findByTestId("account-profile");
  expect(screen.getByText("Payment graph")).toBeTruthy();
});

test("a large graph is capped and says how many are shown", async () => {
  const nodes = Array.from({ length: 300 }, (_, i) => ({
    id: `N${i}`,
    bank: "A" as const,
    score: 0.1,
    status: "NEW" as const,
    center: i === 0,
  }));
  vi.mocked(fetchAccountGraph).mockResolvedValue({ nodes, edges: [] });
  renderPage();
  await screen.findByTestId("account-profile");
  expect(screen.getByText(/showing \d+ of 300/)).toBeTruthy();
});

test("shows a not-found message for an unknown account", async () => {
  vi.mocked(fetchAccount).mockRejectedValue(new ApiError(404, "Account not found"));
  renderPage();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Account A010482 was not found.");
});

test("shows the error with a retry button when the API fails", async () => {
  vi.mocked(fetchAccount).mockRejectedValueOnce(new Error("boom"));
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByTestId("account-profile")).toBeTruthy();
});
