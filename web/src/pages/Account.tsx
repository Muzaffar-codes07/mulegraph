import { Badge, Card, Group, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import accountFixture from "../api/fixtures/account.json";
import graphFixture from "../api/fixtures/account_graph.json";
import type { AccountGraphResponse, AccountResponse, CaseStatus } from "../api/types";
import { PaymentGraph } from "../components/PaymentGraph";
import { ReasonList } from "../components/ReasonList";
import { rupees } from "../utils/format";

const STATUS_COLOR: Record<CaseStatus, string> = {
  NEW: "indigo",
  FROZEN: "red",
  FALSE: "gray",
};

// Mock data only. #51 swaps these for GET /accounts/{id} and GET /accounts/{id}/graph.
const MOCK_ACCOUNT = accountFixture as AccountResponse;
const MOCK_GRAPH = graphFixture as AccountGraphResponse;

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={600} size="sm">
        {value}
      </Text>
    </div>
  );
}

export function AccountPage() {
  const account = MOCK_ACCOUNT;
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={3}>Account {account.account_id}</Title>
        <Badge color={STATUS_COLOR[account.status]} variant="light">
          {account.status}
        </Badge>
      </Group>

      <Card withBorder radius="md" p="md" data-testid="account-profile">
        <SimpleGrid cols={{ base: 2, md: 5 }}>
          <Field label="Bank" value={account.bank} />
          <Field label="Kind of person" value={account.persona} />
          <Field label="Opened" value={account.opened_at.slice(0, 10)} />
          <Field label="Balance" value={rupees(account.balance_paise)} />
          <Field label="Risk score" value={account.score.toFixed(2)} />
        </SimpleGrid>
      </Card>

      <ReasonList reasons={account.reasons} />

      <Card withBorder radius="md" p="md">
        <Title order={4} mb="sm">
          Payment graph
        </Title>
        <PaymentGraph data={MOCK_GRAPH} />
      </Card>

      <Card withBorder radius="md" p="md">
        <Title order={4} mb="sm">
          Recent payments
        </Title>
        <Table striped withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Time</Table.Th>
              <Table.Th>Direction</Table.Th>
              <Table.Th>Counterparty</Table.Th>
              <Table.Th ta="right">Amount</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {account.recent_payments.map((p) => (
              <Table.Tr key={p.txn_id} data-testid="payment-row">
                <Table.Td>{p.ts.replace("T", " ").slice(0, 16)}</Table.Td>
                <Table.Td>{p.direction === "in" ? "In" : "Out"}</Table.Td>
                <Table.Td>{p.counterparty}</Table.Td>
                <Table.Td ta="right">{rupees(p.amount_paise)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>
    </Stack>
  );
}