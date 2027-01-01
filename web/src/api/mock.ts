import alertsFixture from "./fixtures/alerts.json";
import authFixture from "./fixtures/auth.json";
import type {
  AlertsResponse,
  HealthResponse,
  LoginRequest,
  LoginResponse,
  ResetCasesResponse,
  Role,
  SwitchLevelRequest,
  SwitchLevelResponse,
} from "./types";

interface MockUser {
  username: string;
  password: string;
  access_token: string;
  role: Role;
  name: string;
}

export interface MockResponse {
  status: number;
  body: unknown;
}

const MOCK_USERS = authFixture.users as MockUser[];
const MOCK_ALERTS = alertsFixture as AlertsResponse;

export async function mockFetch(path: string, init?: RequestInit): Promise<MockResponse> {
  const url = new URL(path, "http://mock.local");
  const method = (init?.method ?? "GET").toUpperCase();

  if (url.pathname === "/health" && method === "GET") {
    const body: HealthResponse = { status: "ok", level: 3 };
    return { status: 200, body };
  }

  if (url.pathname === "/auth/login" && method === "POST") {
    const payload = JSON.parse(String(init?.body ?? "{}")) as Partial<LoginRequest>;
    const match = MOCK_USERS.find(
      (u) => u.username === payload.username?.trim() && u.password === payload.password,
    );
    if (!match) {
      return { status: 401, body: { detail: "Invalid username or password." } };
    }
    const body: LoginResponse = {
      access_token: match.access_token,
      role: match.role,
      name: match.name,
    };
    return { status: 200, body };
  }

  const headers = new Headers(init?.headers);
  const auth = headers.get("Authorization");
  if (!auth?.startsWith("Bearer ")) {
    return { status: 401, body: { detail: "Not authenticated." } };
  }
  const token = auth.slice("Bearer ".length).trim();
  const currentUser = MOCK_USERS.find((u) => u.access_token === token);

  if (url.pathname === "/alerts" && method === "GET") {
    const dayParam = url.searchParams.get("day");
    const day = dayParam ? Number(dayParam) : MOCK_ALERTS.day;
    const body: AlertsResponse = {
      ...MOCK_ALERTS,
      day: Number.isFinite(day) ? day : MOCK_ALERTS.day,
    };
    return { status: 200, body };
  }

  if (url.pathname === "/admin/level" && method === "POST") {
    if (currentUser?.role !== "admin") {
      return { status: 403, body: { detail: "Admin role required" } };
    }
    const payload = JSON.parse(String(init?.body ?? "{}")) as Partial<SwitchLevelRequest>;
    const level = Number(payload.level);
    if (![1, 2, 3, 4, 5].includes(level)) {
      return { status: 404, body: { detail: `Level ${payload.level} is not loaded` } };
    }
    const body: SwitchLevelResponse = { level };
    return { status: 200, body };
  }

  if (url.pathname === "/admin/reset" && method === "POST") {
    if (currentUser?.role !== "admin") {
      return { status: 403, body: { detail: "Admin role required" } };
    }
    const body: ResetCasesResponse = { cases_deleted: 4 };
    return { status: 200, body };
  }

  return { status: 404, body: { detail: `Mock route not implemented: ${method} ${url.pathname}` } };
}
