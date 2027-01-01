import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Loader,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { ApiError, fetchAccount, fetchAccountGraph } from "../api/client";
import type { AccountGraphResponse, AccountResponse, CaseStatus } from "../api/types";
import { CaseActions } from "../components/CaseActions";
import { PaymentGraph } from "../components/PaymentGraph";
import { ReasonList } from "../components/ReasonList";
import { rupees } from "../utils/format";

const STATUS_COLOR: Record<CaseStatus, string> = {
  NEW: "indigo",
  FROZEN: "red",
  FALSE: "gray",
};

const GRAPH_HOPS = 2;

interface AccountState {
  key: string | null;
  account: AccountResponse | null;
  graph: AccountGraphResponse | null;
  error: string | null;
}

// The API returns score 0 when an account has never been scored.
function isUnscored(account: AccountResponse): boolean {
  return account.score === 0 && account.reasons.length === 0;
}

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

function AccountBody({
  account,
  graph,
}: {
  account: AccountResponse;
  graph: AccountGraphResponse;
}) {
  const [status, setStatus] = useState<CaseStatus>(account.status);
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={3}>Account {account.account_id}</Title>
        <Badge color={STATUS_COLOR[status]} variant="light">
          {status}
        </Badge>
      </Group>

      <Card withBorder radius="md" p="md" data-testid="account-profile">
        <SimpleGrid cols={{ base: 2, md: 5 }}>
          <Field label="Bank" value={account.bank} />
          <Field label="Kind of person" value={account.persona} />
          <Field label="Opened" value={account.opened_at.slice(0, 10)} />
          <Field label="Balance" value={rupees(account.balance_paise)} />
          <Field
            label="Risk score"
            value={isUnscored(account) ? "Not scored" : account.score.toFixed(2)}
          />
        </SimpleGrid>
      </Card>

      <CaseActions accountId={account.account_id} status={status} onStatusChange={setStatus} />

      {account.reasons.length > 0 ? (
        <ReasonList reasons={account.reasons} />
      ) : (
        <Card withBorder radius="md" p="md" data-testid="no-reasons">
          <Text size="sm" c="dimmed">
            No reasons to show for this account.
          </Text>
        </Card>
      )}

      <Card withBorder radius="md" p="md">
        <Title order={4} mb="sm">
          Payment graph
        </Title>
        <PaymentGraph data={graph} />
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
            {account.recent_payments.length === 0 && (
              <Table.Tr>
                <Table.Td colSpan={4}>
                  <Text size="sm" c="dimmed">
                    No payments yet.
                  </Text>
                </Table.Td>
              </Table.Tr>
            )}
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

export function AccountPage() {
  const { id = "" } = useParams<{ id: string }>();
  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState<AccountState>({
    key: null,
    account: null,
    graph: null,
    error: null,
  });
  const requestKey = `${id}:${reloadKey}`;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    Promise.all([
      fetchAccount(id, controller.signal),
      fetchAccountGraph(id, GRAPH_HOPS, controller.signal),
    ])
      .then(([account, graph]) => {
        if (active) setState({ key: requestKey, account, graph, error: null });
      })
      .catch((err: unknown) => {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        let error = "Unable to load this account from the API. Please try again.";
        if (err instanceof ApiError) {
          error = err.status === 404 ? `Account ${id} was not found.` : err.detail;
        }
        setState({ key: requestKey, account: null, graph: null, error });
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [id, requestKey]);

  if (state.key !== requestKey) {
    return (
      <Group gap="sm" py="md">
        <Loader size="sm" />
        <Text c="dimmed" size="sm">
          Loading account…
        </Text>
      </Group>
    );
  }
  if (state.error || !state.account || !state.graph) {
    return (
      <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
        <Group justify="space-between" align="center" wrap="nowrap">
          <Text size="sm">{state.error}</Text>
          <Button size="xs" variant="light" color="red" onClick={() => setReloadKey((k) => k + 1)}>
            Retry
          </Button>
        </Group>
      </Alert>
    );
  }
  return <AccountBody account={state.account} graph={state.graph} />;
}
