import {
  getMockAccountDetail,
  getMockAccountGraph,
  getMockAlerts,
  getMockCaseAudit,
  MOCK_COMPLAINTS,
  MOCK_RESULTS,
  MOCK_REVEAL_DAY34,
  MOCK_TRACES,
  MOCK_USERS,
} from "./fixtures";
import type {
  AlertsResponse,
  HealthResponse,
  LoginRequest,
  LoginResponse,
  ModelName,
  TraceRequest,
} from "./types";

export interface MockResponse {
  status: number;
  body: unknown;
}

const VALID_MODELS = new Set<ModelName>(["mulegraph", "per_account", "rules"]);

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

  if (url.pathname === "/alerts" && method === "GET") {
    const dayRaw = Number(url.searchParams.get("day") ?? "34");
    const day = Number.isFinite(dayRaw) && dayRaw >= 1 ? Math.floor(dayRaw) : 34;
    const modelParam = (url.searchParams.get("model") ?? "mulegraph") as ModelName;
    const model: ModelName = VALID_MODELS.has(modelParam) ? modelParam : "mulegraph";
    const at = url.searchParams.get("at") ?? undefined;
    const body: AlertsResponse = getMockAlerts(day, model, at);
    return { status: 200, body };
  }

  const graphMatch = url.pathname.match(/^\/accounts\/([^/]+)\/graph$/);
  if (graphMatch && method === "GET") {
    const accountId = decodeURIComponent(graphMatch[1]!);
    const graph = getMockAccountGraph(accountId);
    if (!graph) {
      return { status: 404, body: { detail: `Account ${accountId} not found.` } };
    }
    return { status: 200, body: graph };
  }

  const accountMatch = url.pathname.match(/^\/accounts\/([^/]+)$/);
  if (accountMatch && method === "GET") {
    const accountId = decodeURIComponent(accountMatch[1]!);
    const detail = getMockAccountDetail(accountId);
    if (!detail) {
      return { status: 404, body: { detail: `Account ${accountId} not found.` } };
    }
    return { status: 200, body: detail };
  }

  const auditMatch = url.pathname.match(/^\/cases\/([^/]+)\/audit$/);
  if (auditMatch && method === "GET") {
    const accountId = decodeURIComponent(auditMatch[1]!);
    return { status: 200, body: getMockCaseAudit(accountId) };
  }

  if (url.pathname === "/complaints" && method === "GET") {
    return { status: 200, body: MOCK_COMPLAINTS };
  }

  if (url.pathname === "/trace" && method === "POST") {
    const payload = JSON.parse(String(init?.body ?? "{}")) as Partial<TraceRequest>;
    const rule = payload.rule === "proportional" ? "proportional" : "fifo";
    return { status: 200, body: MOCK_TRACES[rule] };
  }

  if (url.pathname === "/results" && method === "GET") {
    return { status: 200, body: MOCK_RESULTS };
  }

  const revealMatch = url.pathname.match(/^\/replay\/(\d+)\/reveal$/);
  if (revealMatch && method === "GET") {
    if (!auth.includes("admin")) {
      return { status: 403, body: { detail: "Admin access required." } };
    }
    return { status: 200, body: MOCK_REVEAL_DAY34 };
  }

  return { status: 404, body: { detail: `Mock route not implemented: ${method} ${url.pathname}` } };
}
