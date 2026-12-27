import { useState } from "react";
import { Group, NativeSelect, Stack, Text, Title } from "@mantine/core";
import alertsFixture from "../api/fixtures/alerts.json";
import type { AlertsResponse, ModelName } from "../api/types";
import { AlertTable } from "../components/AlertTable";

const DAYS = Array.from({ length: 15 }, (_, i) => String(31 + i));
const METHODS: { value: ModelName; label: string }[] = [
  { value: "mulegraph", label: "MuleGraph" },
  { value: "per_account", label: "Per-account model" },
  { value: "rules", label: "Rules" },
];

// Mock data only. #50 swaps this for GET /alerts?day=&model=.
const MOCK_ALERTS = alertsFixture as AlertsResponse;

export function AlertsPage() {
  const [day, setDay] = useState("34");
  const [method, setMethod] = useState<ModelName>("mulegraph");

  return (
    <Stack gap="md">
      <div>
        <Title order={3}>Alerts</Title>
        <Text c="dimmed" size="sm" mt={4}>
          Daily top-50 alert queue for investigators.
        </Text>
      </div>
      <Group>
        <NativeSelect
          label="Day"
          data={DAYS}
          value={day}
          onChange={(e) => setDay(e.currentTarget.value)}
        />
        <NativeSelect
          label="Method"
          data={METHODS}
          value={method}
          onChange={(e) => setMethod(e.currentTarget.value as ModelName)}
        />
      </Group>
      <AlertTable items={MOCK_ALERTS.items} />
    </Stack>
  );
}
