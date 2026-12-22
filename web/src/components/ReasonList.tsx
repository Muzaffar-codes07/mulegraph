import { Badge, Card, Group, List, Stack, Text, ThemeIcon } from "@mantine/core";
import { IconAlertTriangle } from "@tabler/icons-react";

import type { AccountReason } from "../api/types";

export interface ReasonListProps {
  reasons: (AccountReason | string)[];
}

function normalizeReason(reason: AccountReason | string): AccountReason | { text: string } {
  if (typeof reason === "string") {
    return { text: reason };
  }
  return reason;
}

export function ReasonList({ reasons }: ReasonListProps) {
  return (
    <Card withBorder radius="md" p="md">
      <Stack gap="sm">
        <Group justify="space-between" align="center">
          <Text fw={600} size="sm">
            Why Flagged
          </Text>
          <Badge size="xs" variant="light" color="gray">
            SHAP top factors
          </Badge>
        </Group>

        {reasons.length === 0 ? (
          <Text size="sm" c="dimmed">
            No explanation factors recorded for this checkpoint.
          </Text>
        ) : (
          <List
            spacing="sm"
            size="sm"
            icon={
              <ThemeIcon color="orange" size={20} radius="xl" variant="light">
                <IconAlertTriangle size={12} />
              </ThemeIcon>
            }
          >
            {reasons.map((item, idx) => {
              const normalized = normalizeReason(item);
              const hasMeta = "feature" in normalized;
              return (
                <List.Item key={hasMeta ? `${normalized.feature}-${idx}` : `${idx}`}>
                  <Stack gap={4}>
                    <Text size="sm">{normalized.text}</Text>
                    {hasMeta && (
                      <Group gap={6}>
                        <Badge size="xs" variant="outline" color="gray" ff="monospace">
                          {normalized.feature}
                        </Badge>
                        <Text size="xs" c="dimmed">
                          value: {normalized.value} · impact: +{normalized.shap.toFixed(2)}
                        </Text>
                      </Group>
                    )}
                  </Stack>
                </List.Item>
              );
            })}
          </List>
        )}
      </Stack>
    </Card>
  );
}
