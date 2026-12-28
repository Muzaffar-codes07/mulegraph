import { Badge, Table, Text } from "@mantine/core";
import type { FreezeRow } from "../api/types";
import { rupees } from "../utils/format";

interface FreezeListProps {
  rows: FreezeRow[];
}

export function FreezeList({ rows }: FreezeListProps) {
  return (
    <Table striped withTableBorder>
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Account</Table.Th>
          <Table.Th>Bank</Table.Th>
          <Table.Th ta="right">Stolen money held</Table.Th>
          <Table.Th ta="right">Recoverable</Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {rows.map((row) => (
          <Table.Tr key={row.account_id} data-testid="freeze-row">
            <Table.Td>
              <Text fw={600} size="sm">
                {row.account_id}
              </Text>
            </Table.Td>
            <Table.Td>
              <Badge variant="light" color="gray">
                {row.bank}
              </Badge>
            </Table.Td>
            <Table.Td ta="right">{rupees(row.tainted_held_paise)}</Table.Td>
            <Table.Td ta="right">{rupees(row.recoverable_paise)}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}
