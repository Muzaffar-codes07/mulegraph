import { MantineProvider } from "@mantine/core";
import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Reason } from "../api/types";
import { ReasonList } from "./ReasonList";

const REASONS: Reason[] = [
  { text: "Sent most money out fast", feature: "a", value: 0.9, shap: 0.4 },
  { text: "Many new senders", feature: "b", value: 6, shap: 0.3 },
  { text: "Account is several years old", feature: "c", value: 5, shap: -0.05 },
];

function renderList(reasons: Reason[]) {
  return render(
    <MantineProvider>
      <ReasonList reasons={reasons} />
    </MantineProvider>,
  );
}

test("puts reasons that speak against the alert in their own group", () => {
  renderList(REASONS);
  const forGroup = screen.getByTestId("reasons-for");
  const against = screen.getByTestId("reasons-against");
  expect(within(forGroup).getByText("Sent most money out fast")).toBeTruthy();
  expect(within(forGroup).getByText("Many new senders")).toBeTruthy();
  expect(within(forGroup).queryByText("Account is several years old")).toBeNull();
  expect(screen.getByText("Speaks against it")).toBeTruthy();
  expect(within(against).getByText("Account is several years old")).toBeTruthy();
});

test("hides the against group when no reason speaks against the alert", () => {
  renderList(REASONS.slice(0, 2));
  expect(screen.queryByTestId("reasons-against")).toBeNull();
  expect(screen.queryByText("Speaks against it")).toBeNull();
});

test("says so when there are no reasons", () => {
  renderList([]);
  expect(screen.getByText("No reasons are available for this account.")).toBeTruthy();
});