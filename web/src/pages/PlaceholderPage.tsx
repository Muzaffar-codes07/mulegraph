import { Link, useParams } from "react-router-dom";
import { Alert, Button, Card, Group, Stack, Text, Title } from "@mantine/core";
import { IconArrowLeft, IconInfoCircle } from "@tabler/icons-react";

interface PlaceholderPageProps {
  title: string;
  description: string;
  ticket: string;
  owner: string;
}

export function PlaceholderPage({ title, description, ticket, owner }: PlaceholderPageProps) {
  const params = useParams();
  const detailId = params.id ?? params.complaintId;

  return (
    <Card withBorder radius="md" p="lg" maw={760}>
      <Stack gap="md">
        <Group justify="space-between" align="flex-start">
          <div>
            <Title order={3}>
              {title}
              {detailId ? ` — ${detailId}` : ""}
            </Title>
            <Text c="dimmed" size="sm" mt={4}>
              {description}
            </Text>
          </div>
          <Button
            component={Link}
            to="/alerts"
            variant="light"
            size="xs"
            leftSection={<IconArrowLeft size={14} />}
          >
            Back to Alert Queue
          </Button>
        </Group>

        <Alert icon={<IconInfoCircle size={16} />} color="indigo" variant="light">
          Planned in backlog item <strong>{ticket}</strong> ({owner}). Navigation and route guards
          are wired so linked screens connect cleanly once implemented.
        </Alert>
      </Stack>
    </Card>
  );
}
