import { useState } from "react";
import {
  Alert,
  Button,
  Group,
  NativeSelect,
  Paper,
  Stack,
  Text,
  Title,
} from "@mantine/core";
import { IconAlertCircle, IconCheck, IconLock, IconRefresh, IconTrash } from "@tabler/icons-react";

import { ApiError, resetCases, switchLevel } from "../api/client";
import { useAuth } from "../auth/AuthContext";

const LEVELS = [
  { value: "1", label: "Level 1 (Easiest)" },
  { value: "2", label: "Level 2 (Easy)" },
  { value: "3", label: "Level 3 (Default)" },
  { value: "4", label: "Level 4 (Hard)" },
  { value: "5", label: "Level 5 (Hardest)" },
];

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.detail : fallback;
}

export function SettingsPage() {
  const { user } = useAuth();
  const [selectedLevel, setSelectedLevel] = useState("3");
  const [switching, setSwitching] = useState(false);
  const [levelMessage, setLevelMessage] = useState<string | null>(null);
  const [levelError, setLevelError] = useState<string | null>(null);

  const [confirmReset, setConfirmReset] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetMessage, setResetMessage] = useState<string | null>(null);
  const [resetError, setResetError] = useState<string | null>(null);

  if (user?.role !== "admin") {
    return (
      <Paper withBorder radius="md" p="lg" maw={560}>
        <Title order={4} mb="sm">
          Admin Access Required
        </Title>
        <Alert icon={<IconLock size={16} />} color="red" variant="light" role="alert">
          Only administrators can open Settings.
        </Alert>
      </Paper>
    );
  }

  const handleSwitchLevel = async () => {
    setSwitching(true);
    setLevelMessage(null);
    setLevelError(null);
    try {
      const res = await switchLevel(Number(selectedLevel));
      setLevelMessage(`Active dataset switched to level ${res.level}.`);
    } catch (err) {
      setLevelError(errorMessage(err, "Unable to switch dataset level. Please try again."));
    } finally {
      setSwitching(false);
    }
  };

  const handleConfirmReset = async () => {
    setResetting(true);
    setResetMessage(null);
    setResetError(null);
    try {
      const res = await resetCases();
      setConfirmReset(false);
      setResetMessage(
        `Reset complete: ${res.cases_deleted} ${res.cases_deleted === 1 ? "case" : "cases"} cleared; audit history kept.`,
      );
    } catch (err) {
      setResetError(errorMessage(err, "Unable to reset cases. Please try again."));
    } finally {
      setResetting(false);
    }
  };

  return (
    <Stack gap="md" maw={640}>
      <div>
        <Title order={3}>Settings</Title>
        <Text c="dimmed" size="sm" mt={4}>
          Switch the active difficulty level or clear investigator cases before a demo.
        </Text>
      </div>

      <Paper withBorder p="lg" radius="md">
        <Stack gap="sm">
          <div>
            <Title order={5}>Active dataset level</Title>
            <Text c="dimmed" size="xs" mt={2}>
              Switch to another loaded difficulty level. Unloaded levels return an error.
            </Text>
          </div>

          <Group align="flex-end">
            <NativeSelect
              label="Difficulty level"
              data={LEVELS}
              value={selectedLevel}
              onChange={(e) => setSelectedLevel(e.currentTarget.value)}
            />
            <Button
              leftSection={<IconRefresh size={16} />}
              loading={switching}
              disabled={resetting}
              onClick={handleSwitchLevel}
            >
              Switch level
            </Button>
          </Group>

          {levelMessage && (
            <Alert icon={<IconCheck size={16} />} color="teal" variant="light" role="status">
              {levelMessage}
            </Alert>
          )}
          {levelError && (
            <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
              {levelError}
            </Alert>
          )}
        </Stack>
      </Paper>

      <Paper withBorder p="lg" radius="md">
        <Stack gap="sm">
          <div>
            <Title order={5}>Reset cases</Title>
            <Text c="dimmed" size="xs" mt={2}>
              Deletes all case statuses and notes while preserving the audit history and recording
              this reset.
            </Text>
          </div>

          {!confirmReset ? (
            <Group>
              <Button
                color="red"
                variant="light"
                leftSection={<IconTrash size={16} />}
                disabled={switching || resetting}
                onClick={() => {
                  setResetMessage(null);
                  setResetError(null);
                  setConfirmReset(true);
                }}
              >
                Reset cases
              </Button>
            </Group>
          ) : (
            <Alert
              icon={<IconAlertCircle size={16} />}
              color="red"
              variant="light"
              title="Confirm case reset"
            >
              <Stack gap="xs">
                <Text size="sm">
                  This removes every FROZEN, FALSE, and NEW case record in the database. Audit logs
                  are kept.
                </Text>
                <Group gap="sm">
                  <Button color="red" loading={resetting} onClick={handleConfirmReset}>
                    Confirm reset
                  </Button>
                  <Button
                    variant="default"
                    disabled={resetting}
                    onClick={() => setConfirmReset(false)}
                  >
                    Cancel
                  </Button>
                </Group>
              </Stack>
            </Alert>
          )}

          {resetMessage && (
            <Alert icon={<IconCheck size={16} />} color="teal" variant="light" role="status">
              {resetMessage}
            </Alert>
          )}
          {resetError && (
            <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
              {resetError}
            </Alert>
          )}
        </Stack>
      </Paper>
    </Stack>
  );
}
