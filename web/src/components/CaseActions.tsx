import { useEffect, useState } from "react";
import { Alert, Button, Card, Group, Stack, Text, Textarea, Title } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { ApiError, api } from "../api/client";
import type { CaseStatus } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type CaseActionName = "freeze" | "false_alarm" | "note" | "reopen";

interface CaseResponse {
  status: CaseStatus;
}

interface AuditEntry {
  user: string;
  action: CaseActionName;
  ts: string;
  detail: Record<string, string>;
}

const ACTION_LABEL: Record<CaseActionName, string> = {
  freeze: "Froze the account",
  false_alarm: "Marked as false alarm",
  note: "Added a note",
  reopen: "Reopened the case",
};

interface CaseActionsProps {
  accountId: string;
  status: CaseStatus;
  onStatusChange?: (status: CaseStatus) => void;
}

export function CaseActions({ accountId, status, onStatusChange }: CaseActionsProps) {
  const { user } = useAuth();
  const [current, setCurrent] = useState<CaseStatus>(status);
  const [history, setHistory] = useState<AuditEntry[]>([]);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [note, setNote] = useState("");
  const [historyKey, setHistoryKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const path = `/cases/${encodeURIComponent(accountId)}`;

  useEffect(() => {
    const controller = new AbortController();
    api<AuditEntry[]>(`${path}/audit`, { signal: controller.signal })
      .then((rows) => {
        setHistory(rows);
        setHistoryError(null);
        setHistoryLoaded(true);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setHistoryError(err instanceof ApiError ? err.detail : "Unable to load the history.");
        setHistoryLoaded(true);
      });
    return () => controller.abort();
  }, [path, historyKey]);

  async function act(action: CaseActionName, noteText?: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await api<CaseResponse>(`${path}/action`, {
        method: "POST",
        body: JSON.stringify(noteText ? { action, note: noteText } : { action }),
      });
      setCurrent(res.status);
      onStatusChange?.(res.status);
      if (action === "note") setNote("");
      setHistoryKey((k) => k + 1);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.detail : "The action failed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const isNew = current === "NEW";
  const isAdmin = user?.role === "admin";
  const trimmed = note.trim();

  return (
    <Card withBorder radius="md" p="md" data-testid="case-actions">
      <Title order={4} mb="sm">
        Case actions
      </Title>
      <Stack gap="sm">
        <Group>
          <Button color="red" disabled={!isNew || busy} onClick={() => void act("freeze")}>
            Freeze
          </Button>
          <Button
            variant="default"
            disabled={!isNew || busy}
            onClick={() => void act("false_alarm")}
          >
            False alarm
          </Button>
          {isAdmin && (
            <Button
              variant="light"
              disabled={isNew || busy}
              onClick={() => void act("reopen")}
            >
              Reopen
            </Button>
          )}
        </Group>
        {!isNew && (
          <Text size="sm" c="dimmed" data-testid="case-actions-reason">
            {`This case is already ${current === "FROZEN" ? "frozen" : "marked as a false alarm"}, so Freeze and False alarm are off.${isAdmin ? " Reopen it to act again." : " Ask an admin to reopen it."}`}
          </Text>
        )}

        <Textarea
          label="Note"
          placeholder="Write a note for this case"
          value={note}
          onChange={(e) => setNote(e.currentTarget.value)}
          autosize
          minRows={2}
        />
        <Group>
          <Button
            variant="light"
            disabled={!trimmed || busy}
            onClick={() => void act("note", trimmed)}
          >
            Add note
          </Button>
        </Group>

        {error && (
          <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
            {error}
          </Alert>
        )}

        <div>
          <Text fw={600} size="sm" mb={4}>
            History
          </Text>
          {historyError && (
            <Text size="sm" c="red" data-testid="history-error">
              {historyError}
            </Text>
          )}
          {!historyError && historyLoaded && history.length === 0 && (
            <Text size="sm" c="dimmed">
              Nothing has been done on this account yet.
            </Text>
          )}
          {history.map((entry, i) => (
            <Text size="sm" key={`${entry.ts}-${i}`} data-testid="history-row">
              {`${entry.ts.replace("T", " ").slice(0, 16)} · ${entry.user} · ${ACTION_LABEL[entry.action]}${entry.detail.note ? `: ${entry.detail.note}` : ""}`}
            </Text>
          ))}
        </div>
      </Stack>
    </Card>
  );
}
