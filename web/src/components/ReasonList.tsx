import { Badge, Card, Group, List, Stack, Text, Title } from "@mantine/core";
import type { Reason } from "../api/types";

interface ReasonListProps {
  reasons: Reason[];
}

function ReasonGroup({
  title,
  color,
  testId,
  items,
}: {
  title: string;
  color: string;
  testId: string;
  items: Reason[];
}) {
  return (
    <Stack gap="xs" data-testid={testId}>
      <Title order={5}>{title}</Title>
      <List spacing="xs" size="sm" listStyleType="none">
        {items.map((reason) => (
          <List.Item key={reason.feature}>
            <Group gap="xs" wrap="nowrap" align="flex-start">
              <Badge color={color} variant="light" size="sm" style={{ flexShrink: 0 }}>
                {reason.shap > 0 ? "+" : ""}
                {reason.shap.toFixed(2)}
              </Badge>
              <Text size="sm">{reason.text}</Text>
            </Group>
          </List.Item>
        ))}
      </List>
    </Stack>
  );
}

/** Reasons that raised the score come first. Those with shap below 0 are shown apart. */
export function ReasonList({ reasons }: ReasonListProps) {
  const supporting = reasons.filter((r) => r.shap >= 0);
  const against = reasons.filter((r) => r.shap < 0);
  return (
    <Card withBorder radius="md" p="md">
      <Stack gap="md">
        <Title order={4}>Why flagged</Title>
        {supporting.length > 0 ? (
          <ReasonGroup title="Reasons for the alert" color="red" testId="reasons-for" items={supporting} />
        ) : (
          <Text size="sm" c="dimmed">
            No reasons are available for this account.
          </Text>
        )}
        {against.length > 0 && (
          <ReasonGroup title="Speaks against it" color="teal" testId="reasons-against" items={against} />
        )}
      </Stack>
    </Card>
  );
}