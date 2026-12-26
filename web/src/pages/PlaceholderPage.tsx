import { Alert, Card, Stack, Text, Title } from "@mantine/core";
import { IconInfoCircle } from "@tabler/icons-react";

interface PlaceholderPageProps {
  title: string;
  description: string;
  ticket: string;
}

export function PlaceholderPage({ title, description, ticket }: PlaceholderPageProps) {
  return (
    <Card withBorder radius="md" p="lg" maw={720}>
      <Stack gap="md">
        <div>
          <Title order={3}>{title}</Title>
          <Text c="dimmed" size="sm" mt={4}>
            {description}
          </Text>
        </div>

        <Alert icon={<IconInfoCircle size={16} />} color="indigo" variant="light">
          Placeholder screen wired into the app shell. Planned in issue <strong>{ticket}</strong>.
        </Alert>
      </Stack>
    </Card>
  );
}
