import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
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

test("shows 50 mock alert rows with the pickers", () => {
  renderPage();
  expect(screen.getAllByTestId("alert-row")).toHaveLength(50);
  const day = screen.getByLabelText("Day") as HTMLSelectElement;
  expect(day.options).toHaveLength(15);
  expect(day.options[0]?.value).toBe("31");
  expect(day.options[14]?.value).toBe("45");
  expect(screen.getByLabelText("Method")).toBeTruthy();
  expect(screen.getByText("A010482")).toBeTruthy();
});

test("clicking a row opens the account page", () => {
  renderPage();
  fireEvent.click(screen.getByText("A010482"));
  expect(screen.getByText("Account page")).toBeTruthy();
});
