import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  SegmentedControl,
  Select,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { IconAlertCircle, IconSearch } from "@tabler/icons-react";

import { ApiError, fetchAlerts } from "../api/client";
import type { AlertsResponse, CaseStatus, ModelName } from "../api/types";
import { AlertTable } from "../components/AlertTable";
import { formatSimTime, MODEL_LABELS } from "../utils/format";

const TEST_DAYS = Array.from({ length: 15 }, (_, i) => {
  const day = 31 + i;
  return { value: String(day), label: `Day ${day}` };
});

const MODEL_OPTIONS: { value: ModelName; label: string }[] = [
  { value: "mulegraph", label: MODEL_LABELS.mulegraph },
  { value: "per_account", label: MODEL_LABELS.per_account },
  { value: "rules", label: MODEL_LABELS.rules },
];

type StatusFilter = "ALL" | CaseStatus;

interface AlertsState {
  key: string;
  data: AlertsResponse | null;
  error: string | null;
}

export function AlertsPage() {
  const navigate = useNavigate();
  const [day, setDay] = useState<number>(34);
  const [model, setModel] = useState<ModelName>("mulegraph");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [query, setQuery] = useState("");
  const [retryCount, setRetryCount] = useState(0);
  const [state, setState] = useState<AlertsState>({ key: "", data: null, error: null });

  const requestKey = `${day}:${model}:${retryCount}`;
  const loading = state.key !== requestKey;
  const data = loading ? null : state.data;
  const error = loading ? null : state.error;

  useEffect(() => {
    let active = true;
    fetchAlerts(day, model)
      .then((response) => {
        if (active) {
          setState({ key: requestKey, data: response, error: null });
        }
      })
      .catch((err) => {
        if (active) {
          setState({
            key: requestKey,
            data: null,
            error: err instanceof ApiError ? err.detail : "Failed to load alerts.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [day, model, requestKey]);

  const counts = useMemo(() => {
    const items = data?.items ?? [];
    return {
      total: items.length,
      NEW: items.filter((item) => item.status === "NEW").length,
      FROZEN: items.filter((item) => item.status === "FROZEN").length,
      FALSE: items.filter((item) => item.status === "FALSE").length,
    };
  }, [data]);

  const filteredRows = useMemo(() => {
    const items = data?.items ?? [];
    const normalized = query.trim().toLowerCase();
    return items.filter((item) => {
      if (statusFilter !== "ALL" && item.status !== statusFilter) {
        return false;
      }
      if (!normalized) {
        return true;
      }
      return (
        item.account_id.toLowerCase().includes(normalized) ||
        item.top_reason.toLowerCase().includes(normalized) ||
        `bank ${item.bank.toLowerCase()}`.includes(normalized)
      );
    });
  }, [data, statusFilter, query]);

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <div>
          <Title order={3}>Daily Alert Queue</Title>
          <Text size="sm" c="dimmed">
            Top {counts.total} new accounts for Day {day}
            {data?.at ? ` · Snapshot ${formatSimTime(data.at)} IST` : ""}
          </Text>
        </div>

        <Group gap="xs">
          <Badge variant="light" color="blue">
            {counts.NEW} New
          </Badge>
          <Badge variant="light" color="red">
            {counts.FROZEN} Frozen
          </Badge>
          <Badge variant="light" color="gray">
            {counts.FALSE} False alarm
          </Badge>
        </Group>
      </Group>

      <Card withBorder radius="md" p="md">
        <Stack gap="md">
          <Group justify="space-between" align="flex-end" wrap="wrap">
            <Group gap="sm" align="flex-end" wrap="wrap">
              <Select
                label="Day"
                aria-label="Day"
                data={TEST_DAYS}
                value={String(day)}
                onChange={(value) => {
                  if (value) setDay(Number(value));
                }}
                w={120}
                allowDeselect={false}
              />
              <Select
                label="Model"
                aria-label="Model"
                data={MODEL_OPTIONS}
                value={model}
                onChange={(value) => {
                  if (value) setModel(value as ModelName);
                }}
                w={260}
                allowDeselect={false}
              />
              <SegmentedControl
                aria-label="Status filter"
                value={statusFilter}
                onChange={(value) => setStatusFilter(value as StatusFilter)}
                data={[
                  { label: "All", value: "ALL" },
                  { label: "New", value: "NEW" },
                  { label: "Frozen", value: "FROZEN" },
                  { label: "False", value: "FALSE" },
                ]}
              />
            </Group>

            <TextInput
              placeholder="Filter account, bank, or reason"
              leftSection={<IconSearch size={15} />}
              value={query}
              onChange={(e) => setQuery(e.currentTarget.value)}
              w={{ base: "100%", sm: 260 }}
              aria-label="Search alerts"
            />
          </Group>

          {error ? (
            <Alert
              icon={<IconAlertCircle size={16} />}
              color="red"
              variant="light"
              title="Could not load alert queue"
            >
              <Group justify="space-between" align="center">
                <Text size="sm">{error}</Text>
                <Button
                  size="xs"
                  variant="light"
                  color="red"
                  onClick={() => setRetryCount((c) => c + 1)}
                >
                  Retry
                </Button>
              </Group>
            </Alert>
          ) : (
            <AlertTable
              rows={filteredRows}
              loading={loading}
              onOpen={(accountId) => navigate(`/accounts/${accountId}`)}
            />
          )}
        </Stack>
      </Card>
    </Stack>
  );
}
