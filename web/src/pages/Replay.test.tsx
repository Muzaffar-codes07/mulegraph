import { MemoryRouter, Route, Routes } from "react-router-dom";
import { MantineProvider } from "@mantine/core";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { setAuthToken } from "../api/client";
import { App } from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { ReplayPage } from "./Replay";

class MockWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  static instances: MockWebSocket[] = [];

  readonly url: string;
  readyState = MockWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(): void {
    this.readyState = MockWebSocket.CLOSED;
  }

  emitOpen(): void {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }

  emitMessage(payload: unknown): void {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }
}

async function signInAndRenderReplay(role: "investigator" | "admin") {
  const { LoginPage } = await import("./Login");
  const utils = render(
    <MantineProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={["/login"]}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/alerts" element={<ReplayPage />} />
            <Route path="/replay" element={<ReplayPage />} />
            <Route path="/accounts/:id" element={<div>Account detail</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </MantineProvider>,
  );

  if (role === "admin") {
    fireEvent.change(screen.getByLabelText(/Username/), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "admin-pass" } });
  } else {
    fireEvent.click(screen.getByRole("button", { name: "Priya (Investigator)" }));
  }
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("heading", { name: "Replay" });
  return utils;
}

beforeEach(() => {
  MockWebSocket.instances = [];
  vi.stubGlobal("WebSocket", MockWebSocket as unknown as typeof WebSocket);
});

afterEach(() => {
  setAuthToken(null);
});

test("streams day 34 payments, fills the queue, and sends pause/resume/speed controls", async () => {
  await signInAndRenderReplay("investigator");

  const daySelect = screen.getByLabelText("Day") as HTMLSelectElement;
  expect(daySelect.value).toBe("34");
  expect(screen.queryByRole("button", { name: "Reveal" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Start" }));
  expect(MockWebSocket.instances).toHaveLength(1);
  const ws = MockWebSocket.instances[0]!;
  expect(ws.url).toContain("/ws/replay");
  expect(ws.url).toContain("day=34");
  expect(ws.url).toContain("speed=5");
  expect(ws.url).toContain("token=");

  act(() => {
    ws.emitOpen();
    ws.emitMessage({ type: "clock", at: "2026-07-04T01:00:00" });
    ws.emitMessage({
      type: "payment",
      ts: "2026-07-04T00:45:10",
      txn_id: 101,
      src: "A010482",
      dst: "A009114",
      amount_paise: 1_500_000,
      touches_queue: true,
    });
    ws.emitMessage({
      type: "queue",
      at: "2026-07-04T01:00:00",
      items: [
        {
          rank: 1,
          account_id: "A010482",
          score: 0.942,
          top_reason: "Fast pass-through within 40 minutes.",
        },
      ],
    });
  });

  expect(screen.getByTestId("replay-clock").textContent).toBe("2026-07-04 01:00:00 IST");
  expect(screen.getAllByTestId("ticker-row")).toHaveLength(1);
  expect(screen.getByText("₹15,000")).toBeTruthy();
  expect(screen.getAllByTestId("replay-queue-row")).toHaveLength(1);
  expect(screen.getByText("Fast pass-through within 40 minutes.")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Pause" }));
  expect(ws.sent.at(-1)).toBe(JSON.stringify({ type: "pause" }));

  fireEvent.change(screen.getByLabelText("Speed"), { target: { value: "1" } });
  expect(ws.sent.at(-1)).toBe(JSON.stringify({ type: "speed", value: 1 }));

  fireEvent.click(screen.getByRole("button", { name: "Resume" }));
  expect(ws.sent.at(-1)).toBe(JSON.stringify({ type: "resume" }));

  act(() => {
    ws.emitMessage({ type: "end" });
  });
  expect(screen.getByText("Day Ended")).toBeTruthy();

  fireEvent.click(screen.getByText("A010482"));
  expect(screen.getByText("Account detail")).toBeTruthy();
});

test("allows admin to press Reveal after day ends and highlights real mules", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        access_token: "admin-jwt",
        role: "admin",
        name: "Admin User",
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({ mules: ["A010482"] }),
    });
  vi.stubGlobal("fetch", fetchMock);

  await signInAndRenderReplay("admin");

  const revealBtn = screen.getByRole("button", { name: "Reveal" }) as HTMLButtonElement;
  expect(revealBtn.disabled).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Start" }));
  const ws = MockWebSocket.instances[0]!;
  act(() => {
    ws.emitOpen();
    ws.emitMessage({
      type: "queue",
      at: "2026-07-04T24:00:00",
      items: [
        { rank: 1, account_id: "A010482", score: 0.94, top_reason: "High pass-through" },
        { rank: 2, account_id: "A009114", score: 0.71, top_reason: "Busy weekend" },
      ],
    });
    ws.emitMessage({ type: "end" });
  });

  expect(revealBtn.disabled).toBe(false);
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "45" } });
  fireEvent.click(revealBtn);

  await waitFor(() => {
    expect(screen.getByText("Ground Truth Revealed")).toBeTruthy();
  });
  expect(new URL(ws.url).searchParams.get("token")).toBe("admin-jwt");
  const rows = screen.getAllByTestId("replay-queue-row");
  expect(rows[0]!.textContent).toContain("Real mule");
  expect(rows[1]!.textContent).toContain("Not mule");
  expect(screen.getByText(/final queue for day 34 are real mules/i)).toBeTruthy();
  expect(fetchMock).toHaveBeenLastCalledWith(
    expect.stringContaining("/replay/34/reveal"),
    expect.any(Object),
  );
});

test("applies speed changed while connecting and checks auth on connection error", async () => {
  vi.stubEnv("VITE_USE_MOCKS", "false");
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        access_token: "expired-jwt",
        role: "investigator",
        name: "Priya Nair",
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({ status: "ok", level: 3 }),
    })
    .mockResolvedValueOnce({
      ok: false,
      status: 401,
      json: async () => ({ detail: "Token expired" }),
    });
  vi.stubGlobal("fetch", fetchMock);

  render(
    <MantineProvider>
      <MemoryRouter initialEntries={["/replay"]}>
        <App />
      </MemoryRouter>
    </MantineProvider>,
  );

  fireEvent.change(screen.getByLabelText(/Username/), { target: { value: "priya" } });
  fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "pass" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("heading", { name: "Replay" });

  fireEvent.click(screen.getByRole("button", { name: "Start" }));
  fireEvent.change(screen.getByLabelText("Speed"), { target: { value: "0.25" } });
  const ws = MockWebSocket.instances[0]!;
  act(() => {
    ws.emitOpen();
  });
  expect(ws.sent).toContain(JSON.stringify({ type: "speed", value: 0.25 }));

  fireEvent.click(screen.getByRole("button", { name: "Restart" }));
  const ws2 = MockWebSocket.instances[1]!;
  act(() => {
    ws2.onerror?.(new Event("error"));
  });

  await waitFor(() => {
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringContaining("/auth/me"),
      expect.any(Object),
    );
  });
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
});
