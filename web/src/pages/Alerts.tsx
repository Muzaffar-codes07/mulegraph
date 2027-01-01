import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Group,
  Loader,
  NativeSelect,
  Paper,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { ApiError, fetchAlerts } from "../api/client";
import type { AlertsResponse, ModelName } from "../api/types";
import { AlertTable } from "../components/AlertTable";

const DAYS = Array.from({ length: 15 }, (_, i) => String(31 + i));
const METHODS: { value: ModelName; label: string }[] = [
  { value: "mulegraph", label: "MuleGraph" },
  { value: "per_account", label: "Per-account model" },
  { value: "rules", label: "Rules" },
];

// Day 1 is 1 June 2026 (simulated IST, no timezone shift).
function formatSimDay(dayNumber: number): string {
  const date = new Date(Date.UTC(2026, 5, dayNumber));
  return date.toLocaleDateString("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

interface AlertsState {
  key: string | null;
  data: AlertsResponse | null;
  error: string | null;
}

export function AlertsPage() {
  const [day, setDay] = useState("34");
  const [method, setMethod] = useState<ModelName>("mulegraph");
  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState<AlertsState>({ key: null, data: null, error: null });

  const requestKey = `${day}:${method}:${reloadKey}`;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    fetchAlerts({ day: Number(day), model: method }, controller.signal)
      .then((res) => {
        if (!active) return;
        setState({ key: requestKey, data: res, error: null });
      })
      .catch((err: unknown) => {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) {
          return;
        }
        setState({
          key: requestKey,
          data: null,
          error:
            err instanceof ApiError
              ? err.detail
              : "Unable to load alerts from the API. Please try again.",
        });
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [day, method, requestKey]);

  const loading = state.key !== requestKey;
  const data = loading ? null : state.data;
  const error = loading ? null : state.error;
  const methodLabel = METHODS.find((m) => m.value === method)?.label ?? method;

  return (
    <Stack gap="md">
      <div>
        <Title order={3}>Alerts</Title>
        <Text c="dimmed" size="sm" mt={4}>
          Daily top-50 alert queue for investigators.
        </Text>
      </div>
      <Group align="flex-end">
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
        {!loading && data && (
          <Text c="dimmed" size="xs" pb={8}>
            Final queue for day {data.day} ({formatSimDay(data.day)})
          </Text>
        )}
      </Group>

      {loading && (
        <Group gap="sm" py="md">
          <Loader size="sm" />
          <Text c="dimmed" size="sm">
            Loading alerts…
          </Text>
        </Group>
      )}

      {!loading && error && (
        <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
          <Group justify="space-between" align="center" wrap="nowrap">
            <Text size="sm">{error}</Text>
            <Button
              size="xs"
              variant="light"
              color="red"
              onClick={() => setReloadKey((k) => k + 1)}
            >
              Retry
            </Button>
          </Group>
        </Alert>
      )}

      {!loading && !error && data && data.items.length === 0 && (
        <Paper withBorder p="lg" radius="md">
          <Text fw={500} size="sm">
            No alerts for day {day}
          </Text>
          <Text c="dimmed" size="xs" mt={4}>
            The queue returned no flagged accounts for {methodLabel} on day {day}.
          </Text>
        </Paper>
      )}

      {!loading && !error && data && data.items.length > 0 && <AlertTable items={data.items} />}
    </Stack>
  );
}
