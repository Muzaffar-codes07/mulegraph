import { Badge, Group, Progress, Skeleton, Stack, Table, Text } from "@mantine/core";

import type { AlertItem, CaseStatus } from "../api/types";
import { formatBank, formatPersona, formatScore } from "../utils/format";

export interface AlertTableProps {
  rows: AlertItem[];
  onOpen: (accountId: string) => void;
  loading?: boolean;
}

const STATUS_COLORS: Record<CaseStatus, string> = {
  NEW: "blue",
  FROZEN: "red",
  FALSE: "gray",
};

function scoreColor(score: number): string {
  if (score >= 0.85) return "red";
  if (score >= 0.65) return "orange";
  return "yellow";
}

export function AlertTable({ rows, onOpen, loading = false }: AlertTableProps) {
  if (loading) {
    return (
      <Stack gap="xs" data-testid="alert-table-loading">
        {Array.from({ length: 8 }, (_, idx) => (
          <Skeleton key={idx} height={38} radius="sm" />
        ))}
      </Stack>
    );
  }

  if (rows.length === 0) {
    return (
      <Text c="dimmed" ta="center" py="xl">
        No accounts match the selected filters.
      </Text>
    );
  }

  return (
    <Table.ScrollContainer minWidth={820}>
      <Table striped highlightOnHover withTableBorder verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr>
            <Table.Th w={52}>#</Table.Th>
            <Table.Th w={115}>Account</Table.Th>
            <Table.Th w={90}>Bank</Table.Th>
            <Table.Th w={110}>Persona</Table.Th>
            <Table.Th w={130}>Risk</Table.Th>
            <Table.Th w={95}>Status</Table.Th>
            <Table.Th>Top reason</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((row) => (
            <Table.Tr
              key={row.account_id}
              onClick={() => onOpen(row.account_id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onOpen(row.account_id);
                }
              }}
              tabIndex={0}
              style={{ cursor: "pointer" }}
              data-testid={`alert-row-${row.account_id}`}
            >
              <Table.Td>
                <Text size="sm" c="dimmed" fw={500}>
                  {row.rank}
                </Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm" fw={600} ff="monospace">
                  {row.account_id}
                </Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{formatBank(row.bank)}</Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm" c="dimmed">
                  {formatPersona(row.persona)}
                </Text>
              </Table.Td>
              <Table.Td>
                <Group gap="xs" wrap="nowrap">
                  <Text size="sm" fw={600} w={36} ff="monospace">
                    {formatScore(row.score)}
                  </Text>
                  <Progress
                    value={Math.round(row.score * 100)}
                    color={scoreColor(row.score)}
                    size="sm"
                    w={60}
                    aria-label={`Risk score ${formatScore(row.score)}`}
                  />
                </Group>
              </Table.Td>
              <Table.Td>
                <Badge size="sm" variant="light" color={STATUS_COLORS[row.status]}>
                  {row.status}
                </Badge>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{row.top_reason}</Text>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}
