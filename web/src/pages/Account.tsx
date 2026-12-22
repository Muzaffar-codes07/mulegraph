import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Grid,
  Group,
  Skeleton,
  Stack,
  Table,
  Text,
  Timeline,
  Title,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconArrowLeft,
  IconCheck,
  IconHistory,
  IconNotes,
  IconSnowflake,
} from "@tabler/icons-react";

import {
  ApiError,
  fetchAccountDetail,
  fetchAccountGraph,
  fetchCaseAudit,
} from "../api/client";
import type {
  AccountDetailResponse,
  AccountGraphResponse,
  AuditEntry,
  CaseStatus,
} from "../api/types";
import { PaymentGraph } from "../components/PaymentGraph";
import { ReasonList } from "../components/ReasonList";
import {
  formatBank,
  formatPersona,
  formatScore,
  formatSimTime,
  rupees,
} from "../utils/format";

interface AccountLoadState {
  key: string;
  detail: AccountDetailResponse | null;
  graph: AccountGraphResponse | null;
  audit: AuditEntry[];
  error: string | null;
}

const STATUS_COLORS: Record<CaseStatus, string> = {
  NEW: "blue",
  FROZEN: "red",
  FALSE: "gray",
};

function scoreBadgeColor(score: number): string {
  if (score >= 0.85) return "red";
  if (score >= 0.65) return "orange";
  return "yellow";
}

export function AccountPage() {
  const { id = "" } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [retryCount, setRetryCount] = useState(0);
  const [state, setState] = useState<AccountLoadState>({
    key: "",
    detail: null,
    graph: null,
    audit: [],
    error: null,
  });

  const requestKey = `${id}:${retryCount}`;
  const loading = state.key !== requestKey;
  const detail = loading ? null : state.detail;
  const graph = loading ? null : state.graph;
  const audit = loading ? [] : state.audit;
  const error = loading ? null : state.error;

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.all([fetchAccountDetail(id), fetchAccountGraph(id, 2), fetchCaseAudit(id)])
      .then(([detailRes, graphRes, auditRes]) => {
        if (active) {
          setState({
            key: requestKey,
            detail: detailRes,
            graph: graphRes,
            audit: auditRes,
            error: null,
          });
        }
      })
      .catch((err) => {
        if (active) {
          setState({
            key: requestKey,
            detail: null,
            graph: null,
            audit: [],
            error: err instanceof ApiError ? err.detail : "Failed to load account details.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [id, requestKey]);

  return (
    <Stack gap="md">
      <Group justify="space-between" align="center" wrap="wrap">
        <Button
          component={Link}
          to="/alerts"
          variant="subtle"
          color="gray"
          size="xs"
          leftSection={<IconArrowLeft size={15} />}
        >
          Back to Alert Queue
        </Button>
      </Group>

      {error ? (
        <Alert
          icon={<IconAlertCircle size={16} />}
          color="red"
          variant="light"
          title="Could not load account"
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
      ) : loading || !detail ? (
        <Stack gap="md" data-testid="account-loading">
          <Skeleton height={86} radius="md" />
          <Grid>
            <Grid.Col span={{ base: 12, lg: 8 }}>
              <Skeleton height={460} radius="md" />
            </Grid.Col>
            <Grid.Col span={{ base: 12, lg: 4 }}>
              <Skeleton height={280} radius="md" />
            </Grid.Col>
          </Grid>
        </Stack>
      ) : (
        <>
          <Card withBorder radius="md" p="md">
            <Group justify="space-between" align="center" wrap="wrap" gap="md">
              <Stack gap={4}>
                <Group gap="xs" wrap="wrap">
                  <Title order={3} ff="monospace">
                    {detail.account_id}
                  </Title>
                  <Badge variant="light" color="indigo">
                    {formatBank(detail.bank)}
                  </Badge>
                  <Badge variant="outline" color="gray">
                    {formatPersona(detail.persona)}
                  </Badge>
                  <Badge variant="light" color={STATUS_COLORS[detail.status]}>
                    {detail.status}
                  </Badge>
                </Group>
                <Text size="sm" c="dimmed">
                  Opened {formatSimTime(detail.opened_at)} IST
                </Text>
              </Stack>

              <Group gap="xl" wrap="wrap">
                <Stack gap={2} align="flex-end">
                  <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
                    Current Balance
                  </Text>
                  <Text size="lg" fw={700} data-testid="account-balance">
                    {rupees(detail.balance_paise)}
                  </Text>
                </Stack>
                <Stack gap={2} align="flex-end">
                  <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
                    Risk Score
                  </Text>
                  <Badge size="lg" color={scoreBadgeColor(detail.score)} variant="filled">
                    {formatScore(detail.score)}
                  </Badge>
                </Stack>
              </Group>
            </Group>
          </Card>

          <Grid gutter="md" align="flex-start">
            <Grid.Col span={{ base: 12, lg: 8 }}>
              <Stack gap="md">
                {graph && (
                  <PaymentGraph
                    nodes={graph.nodes}
                    edges={graph.edges}
                    focusId={detail.account_id}
                    onSelect={(nextId) => navigate(`/accounts/${nextId}`)}
                  />
                )}

                <Card withBorder radius="md" p="md">
                  <Stack gap="sm">
                    <Group justify="space-between">
                      <Text fw={600} size="sm">
                        Recent Payments
                      </Text>
                      <Text size="xs" c="dimmed">
                        {detail.recent_payments.length} transactions
                      </Text>
                    </Group>

                    <Table.ScrollContainer minWidth={560}>
                      <Table striped highlightOnHover verticalSpacing="xs">
                        <Table.Thead>
                          <Table.Tr>
                            <Table.Th>Txn ID</Table.Th>
                            <Table.Th>Time (IST)</Table.Th>
                            <Table.Th>Direction</Table.Th>
                            <Table.Th>Counterparty</Table.Th>
                            <Table.Th ta="right">Amount</Table.Th>
                          </Table.Tr>
                        </Table.Thead>
                        <Table.Tbody>
                          {detail.recent_payments.map((pmt) => (
                            <Table.Tr key={pmt.txn_id}>
                              <Table.Td>
                                <Text size="sm" ff="monospace" c="dimmed">
                                  #{pmt.txn_id}
                                </Text>
                              </Table.Td>
                              <Table.Td>
                                <Text size="sm">{formatSimTime(pmt.ts)}</Text>
                              </Table.Td>
                              <Table.Td>
                                <Badge
                                  size="xs"
                                  variant="light"
                                  color={pmt.direction === "in" ? "teal" : "grape"}
                                >
                                  {pmt.direction === "in" ? "IN" : "OUT"}
                                </Badge>
                              </Table.Td>
                              <Table.Td>
                                {pmt.counterparty.startsWith("CASH_") ? (
                                  <Text size="sm" ff="monospace" c="dimmed">
                                    {pmt.counterparty}
                                  </Text>
                                ) : (
                                  <Anchor
                                    component={Link}
                                    to={`/accounts/${pmt.counterparty}`}
                                    size="sm"
                                    ff="monospace"
                                  >
                                    {pmt.counterparty}
                                  </Anchor>
                                )}
                              </Table.Td>
                              <Table.Td ta="right">
                                <Text size="sm" fw={600}>
                                  {rupees(pmt.amount_paise)}
                                </Text>
                              </Table.Td>
                            </Table.Tr>
                          ))}
                        </Table.Tbody>
                      </Table>
                    </Table.ScrollContainer>
                  </Stack>
                </Card>
              </Stack>
            </Grid.Col>

            <Grid.Col span={{ base: 12, lg: 4 }}>
              <Stack gap="md">
                <ReasonList reasons={detail.reasons} />

                <Card withBorder radius="md" p="md">
                  <Stack gap="sm">
                    <Group justify="space-between">
                      <Text fw={600} size="sm">
                        Case Actions
                      </Text>
                      <Badge size="xs" variant="outline" color="gray">
                        B17 · Week 5
                      </Badge>
                    </Group>
                    <Group gap="xs" wrap="wrap">
                      <Button
                        size="xs"
                        color="red"
                        variant="light"
                        leftSection={<IconSnowflake size={14} />}
                        disabled
                      >
                        Freeze
                      </Button>
                      <Button
                        size="xs"
                        color="gray"
                        variant="light"
                        leftSection={<IconCheck size={14} />}
                        disabled
                      >
                        False alarm
                      </Button>
                      <Button
                        size="xs"
                        variant="default"
                        leftSection={<IconNotes size={14} />}
                        disabled
                      >
                        Add note
                      </Button>
                    </Group>
                    <Text size="xs" c="dimmed">
                      Live case updates and audit writes connect when the backend case endpoints land
                      in Week 5.
                    </Text>
                  </Stack>
                </Card>

                <Card withBorder radius="md" p="md">
                  <Stack gap="sm">
                    <Group gap="xs">
                      <IconHistory size={16} color="var(--mantine-color-dimmed)" />
                      <Text fw={600} size="sm">
                        Audit History
                      </Text>
                    </Group>

                    {audit.length === 0 ? (
                      <Text size="sm" c="dimmed">
                        No audit events recorded yet.
                      </Text>
                    ) : (
                      <Timeline active={audit.length - 1} bulletSize={18} lineWidth={2}>
                        {audit.map((entry, idx) => (
                          <Timeline.Item
                            key={`${entry.ts}-${idx}`}
                            title={
                              <Group gap={6}>
                                <Text size="xs" fw={600}>
                                  {entry.action}
                                </Text>
                                <Text size="xs" c="dimmed">
                                  by {entry.user}
                                </Text>
                              </Group>
                            }
                          >
                            {entry.detail.note && (
                              <Text size="xs" c="dimmed" mt={2}>
                                {entry.detail.note}
                              </Text>
                            )}
                            <Text size="xs" c="dimmed" mt={2}>
                              {formatSimTime(entry.ts)} IST
                            </Text>
                          </Timeline.Item>
                        ))}
                      </Timeline>
                    )}
                  </Stack>
                </Card>
              </Stack>
            </Grid.Col>
          </Grid>
        </>
      )}
    </Stack>
  );
}
