import { useState } from "react";
import { useParams } from "react-router-dom";
import {
  Alert,
  Card,
  Group,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import traceFixture from "../api/fixtures/trace.json";
import type { TraceResponse } from "../api/types";
import { FreezeList } from "../components/FreezeList";
import { TraceSankey } from "../components/TraceSankey";
import { rupees } from "../utils/format";

type Rule = "fifo" | "proportional";

// Mock data only. #67 swaps this for POST /trace with the chosen rule.
const MOCK_TRACE = traceFixture as TraceResponse;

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
  const { complaintId } = useParams();
  const [rule, setRule] = useState<Rule>("fifo");
  const trace = MOCK_TRACE;
  const recoverable = trace.freeze_list.reduce((sum, row) => sum + row.recoverable_paise, 0);
  return (
    <Stack gap="md">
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
          onChange={(value) => setRule(value as Rule)}
          data={[
            { value: "fifo", label: "FIFO" },
            { value: "proportional", label: "Proportional" },
          ]}
        />
      </Group>

      {rule === "proportional" && (
        <Alert color="yellow" variant="light" data-testid="rule-note">
          Mock data has only the FIFO trace. The real rule is applied when this page uses the API.
        </Alert>
      )}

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
        <Title order={4} mb="sm">
          Accounts to freeze
        </Title>
        <FreezeList rows={trace.freeze_list} />
      </Card>
    </Stack>
  );
}
