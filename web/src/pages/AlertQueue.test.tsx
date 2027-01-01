import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setAuthToken } from "../api/client";
import { AlertsPage } from "./Alerts";

function renderPage() {
  return render(
    <MantineProvider>
      <MemoryRouter initialEntries={["/alerts"]}>
        <Routes>
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/accounts/:id" element={<div>Account page</div>} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

beforeEach(() => {
  setAuthToken("mock-jwt-priya-investigator");
});

afterEach(() => {
  setAuthToken(null);
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

test("shows 50 alert rows with the pickers", async () => {
  renderPage();
  expect(await screen.findAllByTestId("alert-row")).toHaveLength(50);
  const day = screen.getByLabelText("Day") as HTMLSelectElement;
  expect(day.options).toHaveLength(15);
  expect(day.options[0]?.value).toBe("31");
  expect(day.options[14]?.value).toBe("45");
  expect(screen.getByLabelText("Method")).toBeTruthy();
  expect(screen.getByText("A010482")).toBeTruthy();
});

test("clicking a row opens the account page", async () => {
  renderPage();
  fireEvent.click(await screen.findByText("A010482"));
  expect(screen.getByText("Account page")).toBeTruthy();
});

test("shows an empty state when the API returns no alerts", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ day: 34, at: "2026-07-04T23:59:59", items: [] }),
    }),
  );

  renderPage();
  expect(await screen.findByText("No alerts for day 34")).toBeTruthy();
  expect(screen.queryAllByTestId("alert-row")).toHaveLength(0);
});

test("shows an error alert on API failure and retries", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ detail: "No active dataset loaded" }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        day: 34,
        at: "2026-07-04T23:59:59",
        items: [
          {
            rank: 1,
            account_id: "A999001",
            bank: "A",
            persona: "student",
            score: 0.912,
            status: "NEW",
            top_reason: "High pass-through ratio",
          },
        ],
      }),
    });
  vi.stubGlobal("fetch", fetchMock);

  renderPage();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("No active dataset loaded");

  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("A999001")).toBeTruthy();
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("refetches alerts when day or method changes", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  const fetchMock = vi.fn().mockImplementation(async (input: string) => ({
    ok: true,
    json: async () => ({
      day: Number(new URL(input).searchParams.get("day")),
      at: "2026-07-05T23:59:59",
      items: [],
    }),
  }));
  vi.stubGlobal("fetch", fetchMock);

  renderPage();
  await screen.findByText("No alerts for day 34");
  expect(screen.getByText("Final queue for day 34 (4 July 2026)")).toBeTruthy();

  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "35" } });
  await screen.findByText("No alerts for day 35");
  expect(screen.getByText("Final queue for day 35 (5 July 2026)")).toBeTruthy();
  expect(String(fetchMock.mock.calls.at(-1)?.[0])).toContain("day=35&model=mulegraph");

  fireEvent.change(screen.getByLabelText("Method"), { target: { value: "rules" } });

  await waitFor(() => {
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.some((u) => u.includes("day=35") && u.includes("model=rules"))).toBe(true);
  });
});
