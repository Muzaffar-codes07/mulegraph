import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { ReasonList } from "./ReasonList";

test("renders structured SHAP reason factors with feature badges", () => {
  render(
    <MantineProvider>
      <ReasonList
        reasons={[
          {
            text: "Received ₹48,000 from 9 new senders in 3 hours, then sent 96% out within 20 minutes",
            feature: "pass_through_24h",
            value: 0.96,
            shap: 0.42,
          },
          {
            text: "Connected to accounts that behave like mules across 5 external banks",
            feature: "network_pattern",
            value: 0.89,
            shap: 0.27,
          },
        ]}
      />
    </MantineProvider>,
  );

  expect(screen.getByText("Why Flagged")).toBeTruthy();
  expect(
    screen.getByText(
      "Received ₹48,000 from 9 new senders in 3 hours, then sent 96% out within 20 minutes",
    ),
  ).toBeTruthy();
  expect(screen.getByText("pass_through_24h")).toBeTruthy();
  expect(screen.getByText("value: 0.96 · impact: +0.42")).toBeTruthy();
});

test("renders plain string reasons and empty fallback", () => {
  const { rerender } = render(
    <MantineProvider>
      <ReasonList reasons={["Dormant for 140 days before sudden spike"]} />
    </MantineProvider>,
  );
  expect(screen.getByText("Dormant for 140 days before sudden spike")).toBeTruthy();

  rerender(
    <MantineProvider>
      <ReasonList reasons={[]} />
    </MantineProvider>,
  );
  expect(screen.getByText("No explanation factors recorded for this checkpoint.")).toBeTruthy();
});
