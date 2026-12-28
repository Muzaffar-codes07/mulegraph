import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import traceFixture from "../api/fixtures/trace.json";
import type { TraceResponse } from "../api/types";
import { layoutSankey } from "../components/TraceSankey";
import { TracePage } from "./Trace";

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

test("shows the totals in rupees", () => {
  renderPage();
  expect(screen.getByText("Trace C0221")).toBeTruthy();
  expect(within(screen.getByTestId("total-stolen")).getByText("₹1,95,000")).toBeTruthy();
  expect(within(screen.getByTestId("total-lost")).getByText("₹75,000")).toBeTruthy();
  // 28,00,000 + 27,00,000 + 20,00,000 + 18,00,000 + 15,00,000 paise
  expect(within(screen.getByTestId("total-recoverable")).getByText("₹1,08,000")).toBeTruthy();
});

test("draws every node and link and lists the accounts to freeze", () => {
  renderPage();
  expect(screen.getAllByTestId("sankey-node")).toHaveLength(9);
  expect(screen.getAllByTestId("sankey-link")).toHaveLength(8);
  expect(screen.queryByTestId("sankey-backward")).toBeNull();
  expect(screen.getAllByTestId("freeze-row")).toHaveLength(5);
});

test("the rule switch changes the rule and says the mock has only FIFO", () => {
  renderPage();
  expect(screen.queryByTestId("rule-note")).toBeNull();
  fireEvent.click(screen.getByLabelText("Proportional"));
  expect(screen.getByTestId("rule-note")).toBeTruthy();
  fireEvent.click(screen.getByLabelText("FIFO"));
  expect(screen.queryByTestId("rule-note")).toBeNull();
});

test("a link back to an earlier account is listed, not drawn", () => {
  const fixture = traceFixture as TraceResponse;
  const loop = { source: "A016738", target: "A010482", amount_paise: 100000 };
  const layout = layoutSankey(fixture.nodes, [...fixture.links, loop]);
  expect(layout.drawn).toHaveLength(8);
  expect(layout.backward).toEqual([loop]);
});
