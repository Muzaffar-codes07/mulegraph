import { useCallback, useEffect, useRef, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const WS_URL = API_URL.replace(/^http/, "ws");

interface ReplayPayment {
  type: "payment";
  ts: string;
  txn_id: number;
  src: string;
  dst: string;
  amount_paise: number;
  touches_queue: boolean;
}

interface ReplayQueueItem {
  rank: number;
  account_id: string;
  score: number;
  top_reason: string;
}

type ReplayState = "idle" | "running" | "paused" | "ended";

const formatRupees = (paise: number): string =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);

export interface ReplayProps {
  token?: string;
}

export function Replay({ token }: ReplayProps) {
  const [day, setDay] = useState(34);
  const [speed, setSpeed] = useState(5);
  const [state, setState] = useState<ReplayState>("idle");
  const [clock, setClock] = useState<string>("--");
  const [payments, setPayments] = useState<ReplayPayment[]>([]);
  const [queue, setQueue] = useState<ReplayQueueItem[]>([]);
  const [revealedMules, setRevealedMules] = useState<Set<string> | null>(null);
  const [error, setError] = useState<string | null>(null);

  const socketRef = useRef<WebSocket | null>(null);

  const stop = useCallback(() => {
    if (socketRef.current) {
      try {
        socketRef.current.send(JSON.stringify({ type: "stop" }));
        socketRef.current.close();
      } catch {
        // Ignore close errors
      }
      socketRef.current = null;
    }
    setState("idle");
  }, []);

  useEffect(() => stop, [stop]);

  const start = () => {
    stop();
    setError(null);
    setPayments([]);
    setQueue([]);
    setRevealedMules(null);
    setClock("--");

    const params = new URLSearchParams({ day: String(day), speed: String(speed) });
    if (token) params.set("token", token);
    const ws = new WebSocket(`${WS_URL}/ws/replay?${params.toString()}`);
    socketRef.current = ws;
    setState("running");

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "clock") {
        setClock(msg.at);
      } else if (msg.type === "payment") {
        setPayments((prev) => [msg as ReplayPayment, ...prev].slice(0, 60));
      } else if (msg.type === "queue") {
        setQueue(msg.items ?? []);
      } else if (msg.type === "end") {
        setState("ended");
      } else if (msg.type === "error") {
        setError(msg.detail ?? "Replay error");
      }
    };

    ws.onerror = () => {
      setError("WebSocket connection error");
      setState("idle");
    };

    ws.onclose = () => {
      socketRef.current = null;
    };
  };

  const togglePause = () => {
    const ws = socketRef.current;
    if (!ws) return;
    if (state === "running") {
      ws.send(JSON.stringify({ type: "pause" }));
      setState("paused");
    } else if (state === "paused") {
      ws.send(JSON.stringify({ type: "resume" }));
      setState("running");
    }
  };

  const changeSpeed = (value: number) => {
    setSpeed(value);
    if (socketRef.current) {
      socketRef.current.send(JSON.stringify({ type: "speed", value }));
    }
  };

  const revealTruth = async () => {
    setError(null);
    try {
      const headers: Record<string, string> = {};
      if (token) headers.Authorization = `Bearer ${token}`;
      const res = await fetch(`${API_URL}/replay/${day}/reveal`, { headers });
      if (!res.ok) {
        setError("Reveal requires admin login after replay completes.");
        return;
      }
      const data = (await res.json()) as { mules: string[] };
      setRevealedMules(new Set(data.mules));
    } catch {
      setError("Failed to fetch ground-truth reveal.");
    }
  };

  return (
    <section style={{ padding: "1.5rem", fontFamily: "system-ui, sans-serif" }}>
      <header style={{ display: "flex", gap: "1rem", alignItems: "center", flexWrap: "wrap" }}>
        <h2 style={{ margin: 0 }}>Replay Mode</h2>
        <label>
          Day{" "}
          <input
            type="number"
            min={0}
            max={60}
            value={day}
            onChange={(e) => setDay(Number(e.target.value))}
            style={{ width: 64 }}
          />
        </label>
        <label>
          Speed (sec/hr){" "}
          <select value={speed} onChange={(e) => changeSpeed(Number(e.target.value))}>
            <option value={2}>2s / hr (Fast)</option>
            <option value={5}>5s / hr (Demo)</option>
            <option value={10}>10s / hr (Slow)</option>
          </select>
        </label>
        <button type="button" onClick={start}>
          Start
        </button>
        <button type="button" onClick={togglePause} disabled={state !== "running" && state !== "paused"}>
          {state === "paused" ? "Resume" : "Pause"}
        </button>
        <button type="button" onClick={stop} disabled={state === "idle"}>
          Stop
        </button>
        {state === "ended" && (
          <button type="button" onClick={revealTruth}>
            Reveal Ground Truth
          </button>
        )}
        <span data-testid="replay-clock" style={{ marginLeft: "auto", fontWeight: 600 }}>
          Clock: {clock}
        </span>
      </header>

      {error && (
        <p role="alert" style={{ color: "#b91c1c" }}>
          {error}
        </p>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "1.5rem", marginTop: "1rem" }}>
        <div>
          <h3>Payment Ticker</h3>
          <ul style={{ listStyle: "none", padding: 0, maxHeight: 420, overflowY: "auto" }}>
            {payments.map((p) => (
              <li
                key={p.txn_id}
                style={{
                  padding: "0.35rem 0.5rem",
                  borderBottom: "1px solid #e5e7eb",
                  background: p.touches_queue ? "#fef3c7" : "transparent",
                }}
              >
                <code>{p.src}</code> → <code>{p.dst}</code> <strong>{formatRupees(p.amount_paise)}</strong>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <h3>Running Top-50 Queue</h3>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <th align="left">#</th>
                <th align="left">Account</th>
                <th align="right">Score</th>
                {revealedMules && <th align="left">Truth</th>}
              </tr>
            </thead>
            <tbody>
              {queue.map((item) => {
                const isMule = revealedMules?.has(item.account_id);
                return (
                  <tr key={item.account_id} style={{ borderBottom: "1px solid #e5e7eb" }}>
                    <td>{item.rank}</td>
                    <td>
                      <code>{item.account_id}</code>
                    </td>
                    <td align="right">{item.score.toFixed(3)}</td>
                    {revealedMules && <td>{isMule ? "MULE" : "Clean"}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
