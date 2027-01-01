import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Badge,
  Button,
  Card,
  Grid,
  Group,
  NativeSelect,
  ScrollArea,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconEye,
  IconPlayerPause,
  IconPlayerPlay,
} from "@tabler/icons-react";

import { ApiError, api, getAuthToken } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { rupees } from "../utils/format";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const DAYS = Array.from({ length: 15 }, (_, i) => String(31 + i));
const SPEEDS = [
  { value: "5", label: "1x (5s / hr)" },
  { value: "2.5", label: "2x (2.5s / hr)" },
  { value: "1", label: "5x (1s / hr)" },
  { value: "0.25", label: "20x (0.25s / hr)" },
];
const MAX_TICKER_ITEMS = 60;

type ReplayStatus = "idle" | "connecting" | "streaming" | "paused" | "ended";

interface QueueItem {
  rank: number;
  account_id: string;
  score: number;
  top_reason: string;
}

interface TickerPayment {
  txn_id: number;
  ts: string;
  src: string;
  dst: string;
  amount_paise: number;
  touches_queue: boolean;
}

interface RevealResponse {
  mules: string[];
}

type ReplayMessage =
  | { type: "clock"; at: string }
  | {
      type: "payment";
      ts: string;
      txn_id: number;
      src: string;
      dst: string;
      amount_paise: number;
      touches_queue: boolean;
    }
  | { type: "queue"; at: string; items: QueueItem[] }
  | { type: "end" };

const STATUS_BADGE: Record<ReplayStatus, { color: string; label: string }> = {
  idle: { color: "gray", label: "Idle" },
  connecting: { color: "blue", label: "Connecting" },
  streaming: { color: "teal", label: "Live" },
  paused: { color: "yellow", label: "Paused" },
  ended: { color: "indigo", label: "Day Ended" },
};

function formatIst(iso: string | null): string {
  if (!iso) {
    return "Not started";
  }
  return `${iso.replace("T", " ")} IST`;
}

function buildReplayWsUrl(day: string, speed: string, token: string | null): string {
  const url = new URL("/ws/replay", API_URL);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.searchParams.set("day", day);
  url.searchParams.set("speed", speed);
  if (token) {
    url.searchParams.set("token", token);
  }
  return url.toString();
}

export function ReplayPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const isAdmin = user?.role === "admin";

  const [day, setDay] = useState("34");
  const [replayDay, setReplayDay] = useState("34");
  const [speed, setSpeed] = useState("5");
  const [status, setStatus] = useState<ReplayStatus>("idle");
  const [clockAt, setClockAt] = useState<string | null>(null);
  const [queueAt, setQueueAt] = useState<string | null>(null);
  const [queueItems, setQueueItems] = useState<QueueItem[]>([]);
  const [payments, setPayments] = useState<TickerPayment[]>([]);
  const [paymentCount, setPaymentCount] = useState(0);
  const [revealedMules, setRevealedMules] = useState<string[] | null>(null);
  const [revealLoading, setRevealLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const statusRef = useRef<ReplayStatus>("idle");
  const speedRef = useRef("5");

  const updateStatus = (next: ReplayStatus) => {
    statusRef.current = next;
    setStatus(next);
  };

  const closeActiveSocket = () => {
    const active = wsRef.current;
    if (active) {
      wsRef.current = null;
      active.onopen = null;
      active.onmessage = null;
      active.onerror = null;
      active.onclose = null;
      active.close();
    }
  };

  useEffect(() => closeActiveSocket, []);

  const handleStart = () => {
    const token = getAuthToken();
    if (!token) {
      setError("Sign in against the live API before starting a replay.");
      return;
    }

    closeActiveSocket();
    const startDay = day;
    const initialSpeed = speedRef.current;
    setReplayDay(startDay);
    setError(null);
    setClockAt(null);
    setQueueAt(null);
    setQueueItems([]);
    setPayments([]);
    setPaymentCount(0);
    setRevealedMules(null);
    updateStatus("connecting");

    const ws = new WebSocket(buildReplayWsUrl(startDay, initialSpeed, token));
    wsRef.current = ws;

    ws.onopen = () => {
      if (wsRef.current !== ws) {
        return;
      }
      updateStatus("streaming");
      if (speedRef.current !== initialSpeed) {
        ws.send(JSON.stringify({ type: "speed", value: Number(speedRef.current) }));
      }
    };

    ws.onmessage = (event) => {
      if (wsRef.current !== ws) {
        return;
      }
      let msg: ReplayMessage;
      try {
        msg = JSON.parse(String(event.data)) as ReplayMessage;
      } catch {
        return;
      }

      if (msg.type === "clock") {
        setClockAt(msg.at);
      } else if (msg.type === "payment") {
        setPaymentCount((prev) => prev + 1);
        setPayments((prev) => [
          {
            txn_id: msg.txn_id,
            ts: msg.ts,
            src: msg.src,
            dst: msg.dst,
            amount_paise: msg.amount_paise,
            touches_queue: msg.touches_queue,
          },
          ...prev.slice(0, MAX_TICKER_ITEMS - 1),
        ]);
      } else if (msg.type === "queue") {
        setQueueAt(msg.at);
        setQueueItems(msg.items);
      } else if (msg.type === "end") {
        updateStatus("ended");
        wsRef.current = null;
        ws.close();
      }
    };

    ws.onerror = () => {
      if (wsRef.current !== ws) {
        return;
      }
      const wasConnecting = statusRef.current === "connecting";
      setError("Replay connection failed.");
      updateStatus("idle");
      wsRef.current = null;
      if (wasConnecting) {
        void api("/auth/me").catch(() => {});
      }
    };

    ws.onclose = () => {
      if (wsRef.current !== ws) {
        return;
      }
      if (statusRef.current !== "ended") {
        setError("Replay stream closed before the day ended.");
        updateStatus("idle");
      }
      wsRef.current = null;
    };
  };

  const handleTogglePause = () => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      return;
    }
    if (status === "streaming") {
      ws.send(JSON.stringify({ type: "pause" }));
      updateStatus("paused");
    } else if (status === "paused") {
      ws.send(JSON.stringify({ type: "resume" }));
      updateStatus("streaming");
    }
  };

  const handleSpeedChange = (nextSpeed: string) => {
    speedRef.current = nextSpeed;
    setSpeed(nextSpeed);
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "speed", value: Number(nextSpeed) }));
    }
  };

  const handleReveal = async () => {
    setRevealLoading(true);
    setError(null);
    try {
      const res = await api<RevealResponse>(`/replay/${replayDay}/reveal`);
      setRevealedMules(res.mules);
    } catch (err) {
      const message =
        err instanceof ApiError ? err.detail : "Could not reveal ground-truth mules.";
      setError(message);
    } finally {
      setRevealLoading(false);
    }
  };

  const isRunning = status === "connecting" || status === "streaming" || status === "paused";
  const muleSet = revealedMules ? new Set(revealedMules) : null;
  const caughtCount = muleSet
    ? queueItems.filter((item) => muleSet.has(item.account_id)).length
    : 0;
  const badge = STATUS_BADGE[status];

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <div>
          <Title order={3}>Replay</Title>
          <Text c="dimmed" size="sm" mt={4}>
            Watch simulated payments arrive and the top-50 alert queue update hour by hour.
          </Text>
        </div>
        <Group gap="sm">
          <Badge color={badge.color} variant="light" size="lg">
            {badge.label}
          </Badge>
          <Text fw={600} size="sm" data-testid="replay-clock">
            {formatIst(clockAt)}
          </Text>
        </Group>
      </Group>

      {error && (
        <Alert icon={<IconAlertCircle size={16} />} color="red" variant="light" role="alert">
          {error}
        </Alert>
      )}

      <Card withBorder radius="md" p="md">
        <Group align="flex-end" gap="md" wrap="wrap">
          <NativeSelect
            label="Day"
            data={DAYS}
            value={day}
            disabled={isRunning}
            onChange={(e) => setDay(e.currentTarget.value)}
          />
          <NativeSelect
            label="Speed"
            data={SPEEDS}
            value={speed}
            onChange={(e) => handleSpeedChange(e.currentTarget.value)}
          />
          <Button
            leftSection={<IconPlayerPlay size={16} />}
            onClick={handleStart}
            disabled={status === "connecting"}
          >
            {isRunning ? "Restart" : "Start"}
          </Button>
          <Button
            variant="light"
            leftSection={
              status === "paused" ? <IconPlayerPlay size={16} /> : <IconPlayerPause size={16} />
            }
            onClick={handleTogglePause}
            disabled={status !== "streaming" && status !== "paused"}
          >
            {status === "paused" ? "Resume" : "Pause"}
          </Button>
          {isAdmin && (
            <Button
              color="grape"
              variant="filled"
              leftSection={<IconEye size={16} />}
              onClick={() => void handleReveal()}
              loading={revealLoading}
              disabled={status !== "ended"}
            >
              Reveal
            </Button>
          )}
        </Group>
      </Card>

      {muleSet && (
        <Alert color="grape" variant="light" title="Ground Truth Revealed">
          <strong>{caughtCount}</strong> of the <strong>{queueItems.length}</strong> accounts in
          the final queue for day {replayDay} are real mules. Mules alerted on earlier days are not
          in this queue.
        </Alert>
      )}

      <Grid>
        <Grid.Col span={{ base: 12, lg: 5 }}>
          <Card withBorder radius="md" p="md" h="100%">
            <Group justify="space-between" mb="sm">
              <Title order={5}>Payment Ticker</Title>
              <Text size="xs" c="dimmed">
                {paymentCount} streamed
              </Text>
            </Group>
            {payments.length === 0 ? (
              <Text size="sm" c="dimmed">
                Press Start to stream payments for Day {day}.
              </Text>
            ) : (
              <ScrollArea h={420}>
                <Table withTableBorder striped>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Time</Table.Th>
                      <Table.Th>Route</Table.Th>
                      <Table.Th>Amount</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {payments.map((p) => (
                      <Table.Tr
                        key={p.txn_id}
                        data-testid="ticker-row"
                        bg={p.touches_queue ? "var(--mantine-color-red-0)" : undefined}
                      >
                        <Table.Td>
                          <Text size="xs" c="dimmed">
                            {p.ts.slice(11, 19)}
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Group gap={6} wrap="nowrap">
                            <Text size="xs" fw={600}>
                              {p.src} → {p.dst}
                            </Text>
                            {p.touches_queue && (
                              <Badge color="red" variant="light" size="xs">
                                Queue
                              </Badge>
                            )}
                          </Group>
                        </Table.Td>
                        <Table.Td>
                          <Text size="xs" fw={600}>
                            {rupees(p.amount_paise)}
                          </Text>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            )}
          </Card>
        </Grid.Col>

        <Grid.Col span={{ base: 12, lg: 7 }}>
          <Card withBorder radius="md" p="md" h="100%">
            <Group justify="space-between" mb="sm">
              <Title order={5}>Alert Queue</Title>
              <Text size="xs" c="dimmed">
                {queueAt ? `Updated ${formatIst(queueAt)}` : "Waiting for first hour"}
              </Text>
            </Group>
            {queueItems.length === 0 ? (
              <Text size="sm" c="dimmed">
                The hourly alert queue appears here as each simulated hour completes.
              </Text>
            ) : (
              <ScrollArea h={420}>
                <Table highlightOnHover striped withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Rank</Table.Th>
                      <Table.Th>Account</Table.Th>
                      <Table.Th>Score</Table.Th>
                      {muleSet && <Table.Th>Truth</Table.Th>}
                      <Table.Th>Top reason</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {queueItems.map((item) => {
                      const isMule = muleSet?.has(item.account_id) ?? false;
                      return (
                        <Table.Tr
                          key={item.account_id}
                          data-testid="replay-queue-row"
                          style={{ cursor: "pointer" }}
                          onClick={() => navigate(`/accounts/${item.account_id}`)}
                        >
                          <Table.Td>{item.rank}</Table.Td>
                          <Table.Td>
                            <Text fw={600} size="sm">
                              {item.account_id}
                            </Text>
                          </Table.Td>
                          <Table.Td>{item.score.toFixed(3)}</Table.Td>
                          {muleSet && (
                            <Table.Td>
                              <Badge color={isMule ? "red" : "gray"} variant="light">
                                {isMule ? "Real mule" : "Not mule"}
                              </Badge>
                            </Table.Td>
                          )}
                          <Table.Td>{item.top_reason}</Table.Td>
                        </Table.Tr>
                      );
                    })}
                  </Table.Tbody>
                </Table>
              </ScrollArea>
            )}
          </Card>
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
