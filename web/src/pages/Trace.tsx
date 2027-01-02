import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Group,
  Loader,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import {
  ApiError,
  downloadTraceExport,
  freezeAccount,
  postTrace,
  type TraceExportFormat,
  type TraceRule,
} from "../api/client";
import type { TraceResponse } from "../api/types";
import { FreezeList } from "../components/FreezeList";
import { TraceSankey } from "../components/TraceSankey";
import { rupees } from "../utils/format";

interface TraceState {
  key: string | null;
  trace: TraceResponse | null;
  error: string | null;
}

interface FreezeSummary {
  frozen: number;
  already: number;
  failed: number;
}

function Total({ label, paise, testId }: { label: string; paise: number; testId: string }) {
  return (
    <Card withBorder radius="md" p="md" data-testid={testId}>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={700} size="xl">
        {rupees(paise)}
      </Text>
    </Card>
  );
}

export function TracePage() {
  const { complaintId = "" } = useParams();
  const [rule, setRule] = useState<TraceRule>("fifo");
  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState<TraceState>({ key: null, trace: null, error: null });
  // These are tied to the trace they belong to, so they never show above a different one.
  const [freezingKey, setFreezingKey] = useState<string | null>(null);
  const [summary, setSummary] = useState<{ key: string; value: FreezeSummary } | null>(null);
  const [exportError, setExportError] = useState<{ key: string; message: string } | null>(null);
  const requestKey = `${complaintId}:${rule}:${reloadKey}`;

  useEffect(() => {
    const controller = new AbortController();
    postTrace(complaintId, rule, controller.signal)
      .then((trace) => setState({ key: requestKey, trace, error: null }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        let error = "Unable to trace this complaint from the API. Please try again.";
        if (err instanceof ApiError) {
          error = err.status === 404 ? `Complaint ${complaintId} was not found.` : err.detail;
        }
        setState({ key: requestKey, trace: null, error });
      });
    return () => controller.abort();
  }, [complaintId, rule, requestKey]);

  const trace = state.key === requestKey ? state.trace : null;

  async function freezeAll(rows: TraceResponse["freeze_list"]) {
    const key = requestKey;
    setFreezingKey(key);
    setSummary(null);
    const result: FreezeSummary = { frozen: 0, already: 0, failed: 0 };
    for (const row of rows) {
      try {
        await freezeAccount(row.account_id);
        result.frozen += 1;
      } catch (err: unknown) {
        // The API answers 400 when the account is not NEW, for example already frozen.
        if (err instanceof ApiError && err.status === 400) result.already += 1;
        else result.failed += 1;
      }
    }
    setSummary({ key, value: result });
    setFreezingKey((current) => (current === key ? null : current));
  }

  async function exportTrace(traceId: string, format: TraceExportFormat) {
    const key = requestKey;
    setExportError(null);
    try {
      await downloadTraceExport(traceId, format);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 501) {
        setExportError({ key, message: `${format.toUpperCase()} export is not available yet.` });
      } else {
        setExportError({
          key,
          message:
            err instanceof ApiError ? err.detail : `Unable to download the ${format.toUpperCase()}.`,
        });
      }
    }
  }

  const header = (
    <Group justify="space-between" align="flex-end">
      <div>
        <Title order={3}>Trace {complaintId}</Title>
        <Text c="dimmed" size="sm" mt={4}>
          Where the victim's money went, and which accounts to freeze.
        </Text>
      </div>
      <SegmentedControl
        aria-label="Tracing rule"
        value={rule}
        onChange={(value) => setRule(value as TraceRule)}
        data={[
          { value: "fifo", label: "FIFO" },
          { value: "proportional", label: "Proportional" },
        ]}
      />
    </Group>
  );

  if (state.key !== requestKey) {
    return (
      <Stack gap="md">
        {header}
        <Group gap="sm" py="md">
          <Loader size="sm" />
          <Text c="dimmed" size="sm">
            Tracing…
          </Text>
        </Group>
      </Stack>
    );
  }
  if (state.error || !trace) {
    return (
      <Stack gap="md">
        {header}
        <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
          <Group justify="space-between" align="center" wrap="nowrap">
            <Text size="sm">{state.error}</Text>
            <Button size="xs" variant="light" color="red" onClick={() => setReloadKey((k) => k + 1)}>
              Retry
            </Button>
          </Group>
        </Alert>
      </Stack>
    );
  }

  const shownSummary = summary?.key === requestKey ? summary.value : null;
  const shownExportError = exportError?.key === requestKey ? exportError.message : null;
  const recoverable = trace.freeze_list.reduce((sum, row) => sum + row.recoverable_paise, 0);
  return (
    <Stack gap="md">
      {header}

      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <Total label="Stolen" paise={trace.stolen_paise} testId="total-stolen" />
        <Total label="Lost to cash-out" paise={trace.lost_to_cashout_paise} testId="total-lost" />
        <Total label="Recoverable" paise={recoverable} testId="total-recoverable" />
      </SimpleGrid>

      <Card withBorder radius="md" p="md">
        <Title order={4} mb="sm">
          Money flow
        </Title>
        <TraceSankey nodes={trace.nodes} links={trace.links} />
      </Card>

      <Card withBorder radius="md" p="md">
        <Group justify="space-between" mb="sm">
          <Title order={4}>Accounts to freeze</Title>
          <Group gap="xs">
            <Button
              size="xs"
              variant="default"
              onClick={() => void exportTrace(trace.trace_id, "csv")}
            >
              Download CSV
            </Button>
            <Button
              size="xs"
              variant="default"
              onClick={() => void exportTrace(trace.trace_id, "pdf")}
            >
              Download PDF
            </Button>
            <Button
              size="xs"
              color="red"
              loading={freezingKey === requestKey}
              disabled={trace.freeze_list.length === 0}
              onClick={() => void freezeAll(trace.freeze_list)}
            >
              Freeze all
            </Button>
          </Group>
        </Group>
        {shownSummary && (
          <Alert
            color={shownSummary.failed > 0 ? "yellow" : "green"}
            variant="light"
            mb="sm"
            data-testid="freeze-summary"
          >
            {`Froze ${shownSummary.frozen}, already frozen or closed ${shownSummary.already}, failed ${shownSummary.failed}.`}
          </Alert>
        )}
        {shownExportError && (
          <Alert color="red" variant="light" mb="sm" role="alert" data-testid="export-error">
            {shownExportError}
          </Alert>
        )}
        <FreezeList rows={trace.freeze_list} />
      </Card>
    </Stack>
  );
}