import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import traceFixture from "../api/fixtures/trace.json";
import { ApiError, downloadTraceExport, freezeAccount, postTrace } from "../api/client";
import type { TraceResponse } from "../api/types";
import { layoutSankey } from "../components/TraceSankey";
import { TracePage } from "./Trace";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    postTrace: vi.fn(),
    freezeAccount: vi.fn(),
    downloadTraceExport: vi.fn(),
  };
});

const TRACE = traceFixture as TraceResponse;

beforeEach(() => {
  vi.mocked(postTrace).mockReset().mockResolvedValue(TRACE);
  vi.mocked(freezeAccount).mockReset().mockResolvedValue(undefined);
  vi.mocked(downloadTraceExport).mockReset().mockResolvedValue(undefined);
});

function renderPage() {
  return render(
    <MantineProvider>
      <MemoryRouter initialEntries={["/trace/C0221"]}>
        <Routes>
          <Route path="/trace/:complaintId" element={<TracePage />} />
        </Routes>
      </MemoryRouter>
    </MantineProvider>,
  );
}

test("asks the API to trace the complaint with the chosen rule", async () => {
  renderPage();
  await screen.findByTestId("total-stolen");
  expect(vi.mocked(postTrace).mock.calls[0]?.slice(0, 2)).toEqual(["C0221", "fifo"]);

  fireEvent.click(screen.getByLabelText("Proportional"));
  await waitFor(() =>
    expect(vi.mocked(postTrace).mock.calls.at(-1)?.slice(0, 2)).toEqual([
      "C0221",
      "proportional",
    ]),
  );
});

test("shows the totals in rupees", async () => {
  renderPage();
  expect(await screen.findByText("Trace C0221")).toBeTruthy();
  expect(within(await screen.findByTestId("total-stolen")).getByText("₹1,95,000")).toBeTruthy();
  expect(within(screen.getByTestId("total-lost")).getByText("₹75,000")).toBeTruthy();
  // 28,00,000 + 27,00,000 + 20,00,000 + 18,00,000 + 15,00,000 paise
  expect(within(screen.getByTestId("total-recoverable")).getByText("₹1,08,000")).toBeTruthy();
});

test("draws every node and link and lists the accounts to freeze", async () => {
  renderPage();
  await screen.findByTestId("total-stolen");
  expect(screen.getAllByTestId("sankey-node")).toHaveLength(9);
  expect(screen.getAllByTestId("sankey-link")).toHaveLength(8);
  expect(screen.queryByTestId("sankey-backward")).toBeNull();
  expect(screen.getAllByTestId("freeze-row")).toHaveLength(5);
});

test("shows a not-found message for an unknown complaint", async () => {
  vi.mocked(postTrace).mockRejectedValue(new ApiError(404, "Complaint not found"));
  renderPage();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Complaint C0221 was not found.");
});

test("shows the error with a retry button when the API fails", async () => {
  vi.mocked(postTrace).mockRejectedValueOnce(new Error("boom"));
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByTestId("total-stolen")).toBeTruthy();
});

test("Freeze all freezes every account and counts an already frozen one as done", async () => {
  // The API answers 400 for an account that is not NEW.
  vi.mocked(freezeAccount).mockImplementation(async (id: string) => {
    if (id === TRACE.freeze_list[1]?.account_id) {
      throw new ApiError(400, "Cannot freeze a case with status FROZEN; reopen it first");
    }
  });
  renderPage();
  await screen.findByTestId("total-stolen");
  fireEvent.click(screen.getByRole("button", { name: "Freeze all" }));

  const summary = await screen.findByTestId("freeze-summary");
  expect(summary.textContent).toBe("Froze 4, already frozen or closed 1, failed 0.");
  expect(vi.mocked(freezeAccount).mock.calls.map(([id]) => id)).toEqual(
    TRACE.freeze_list.map((row) => row.account_id),
  );
});

test("Freeze all counts other errors as failed and keeps going", async () => {
  vi.mocked(freezeAccount).mockImplementation(async (id: string) => {
    if (id === TRACE.freeze_list[0]?.account_id) throw new ApiError(500, "boom");
  });
  renderPage();
  await screen.findByTestId("total-stolen");
  fireEvent.click(screen.getByRole("button", { name: "Freeze all" }));

  const summary = await screen.findByTestId("freeze-summary");
  expect(summary.textContent).toBe("Froze 4, already frozen or closed 0, failed 1.");
  expect(vi.mocked(freezeAccount)).toHaveBeenCalledTimes(5);
});

test("the CSV and PDF buttons download the export for this trace", async () => {
  renderPage();
  await screen.findByTestId("total-stolen");
  fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
  await waitFor(() => expect(vi.mocked(downloadTraceExport)).toHaveBeenCalledTimes(2));
  expect(vi.mocked(downloadTraceExport).mock.calls).toEqual([
    [TRACE.trace_id, "csv"],
    [TRACE.trace_id, "pdf"],
  ]);
});

test("a PDF export that is not built yet (501) says so", async () => {
  vi.mocked(downloadTraceExport).mockRejectedValue(new ApiError(501, "Not implemented"));
  renderPage();
  await screen.findByTestId("total-stolen");
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
  const error = await screen.findByTestId("export-error");
  expect(error.textContent).toBe("PDF export is not available yet.");
});

test("the Freeze all message and the export error clear when the rule changes", async () => {
  vi.mocked(downloadTraceExport).mockRejectedValue(new ApiError(501, "Not implemented"));
  renderPage();
  await screen.findByTestId("total-stolen");
  fireEvent.click(screen.getByRole("button", { name: "Freeze all" }));
  await screen.findByTestId("freeze-summary");
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
  await screen.findByTestId("export-error");

  fireEvent.click(screen.getByLabelText("Proportional"));
  await waitFor(() =>
    expect(vi.mocked(postTrace).mock.calls.at(-1)?.[1]).toBe("proportional"),
  );
  await screen.findByTestId("total-stolen");
  expect(screen.queryByTestId("freeze-summary")).toBeNull();
  expect(screen.queryByTestId("export-error")).toBeNull();
});

test("a Freeze all that finishes after the rule changed does not show on the new trace", async () => {
  let finish: () => void = () => {};
  vi.mocked(freezeAccount).mockImplementation(
    () => new Promise<void>((resolve) => (finish = resolve)),
  );
  renderPage();
  await screen.findByTestId("total-stolen");
  fireEvent.click(screen.getByRole("button", { name: "Freeze all" }));

  fireEvent.click(screen.getByLabelText("Proportional"));
  await waitFor(() =>
    expect(vi.mocked(postTrace).mock.calls.at(-1)?.[1]).toBe("proportional"),
  );
  await screen.findByTestId("total-stolen");
  vi.mocked(freezeAccount).mockResolvedValue(undefined);
  finish();

  await waitFor(() => expect(vi.mocked(freezeAccount).mock.calls.length).toBeGreaterThan(1));
  expect(screen.queryByTestId("freeze-summary")).toBeNull();
});

test("a link back to an earlier account is listed, not drawn", () => {
  const loop = { source: "A016738", target: "A010482", amount_paise: 100000 };
  const layout = layoutSankey(TRACE.nodes, [...TRACE.links, loop]);
  expect(layout.drawn).toHaveLength(8);
  expect(layout.backward).toEqual([loop]);
});
