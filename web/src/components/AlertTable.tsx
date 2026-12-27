import { Badge, Table, Text } from "@mantine/core";
import { useNavigate } from "react-router-dom";
import type { AlertItem, CaseStatus } from "../api/types";

const STATUS_COLOR: Record<CaseStatus, string> = {
  NEW: "indigo",
  FROZEN: "red",
  FALSE: "gray",
};

interface AlertTableProps {
  items: AlertItem[];
}

export function AlertTable({ items }: AlertTableProps) {
  const navigate = useNavigate();
  return (
    <Table highlightOnHover striped withTableBorder>
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Rank</Table.Th>
          <Table.Th>Account</Table.Th>
          <Table.Th>Bank</Table.Th>
          <Table.Th>Score</Table.Th>
          <Table.Th>Status</Table.Th>
          <Table.Th>Top reason</Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {items.map((item) => (
          <Table.Tr
            key={item.account_id}
            data-testid="alert-row"
            style={{ cursor: "pointer" }}
            onClick={() => navigate(`/accounts/${item.account_id}`)}
          >
            <Table.Td>{item.rank}</Table.Td>
            <Table.Td>
              <Text fw={600} size="sm">
                {item.account_id}
              </Text>
            </Table.Td>
            <Table.Td>{item.bank}</Table.Td>
            <Table.Td>{item.score.toFixed(3)}</Table.Td>
            <Table.Td>
              <Badge color={STATUS_COLOR[item.status]} variant="light">
                {item.status}
              </Badge>
            </Table.Td>
            <Table.Td>{item.top_reason}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}
