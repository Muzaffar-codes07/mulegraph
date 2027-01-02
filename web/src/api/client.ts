import type {
  AccountGraphResponse,
  AccountResponse,
  AlertsResponse,
  HealthResponse,
  LoginRequest,
  LoginResponse,
  ModelName,
  ResetCasesResponse,
  SwitchLevelResponse,
  TraceResponse,
} from "./types";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function setAuthToken(token: string | null): void {
  authToken = token;
}

export function getAuthToken(): string | null {
  return authToken;
}

export function registerUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function isMockMode(): boolean {
  return import.meta.env.VITE_USE_MOCKS === "true";
}

function formatErrorDetail(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        typeof item === "object" && item !== null && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : String(item),
      )
      .filter(Boolean);
    if (messages.length > 0) {
      return messages.join("; ");
    }
  }
  return `Request failed with status ${status}`;
}

function handleErrorStatus(status: number, path: string, detail: string): never {
  if (status === 401 && path !== "/auth/login") {
    unauthorizedHandler?.();
  }
  throw new ApiError(status, detail);
}

/** Send an authenticated request to the API, or to local mocks when enabled. */
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  if (authToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }

  const requestInit: RequestInit = { ...init, headers };

  if (import.meta.env.VITE_USE_MOCKS === "true") {
    const { mockFetch } = await import("./mock");
    const res = await mockFetch(path, requestInit);
    if (res.status >= 400) {
      const rawDetail =
        typeof res.body === "object" && res.body !== null && "detail" in res.body
          ? (res.body as { detail: unknown }).detail
          : undefined;
      handleErrorStatus(res.status, path, formatErrorDetail(rawDetail, res.status));
    }
    return res.body as T;
  }

  const response = await fetch(`${API_URL}${path}`, requestInit);
  if (!response.ok) {
    let rawDetail: unknown;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      rawDetail = errBody.detail;
    } catch {
      // Ignore non-JSON error bodies.
    }
    handleErrorStatus(response.status, path, formatErrorDetail(rawDetail, response.status));
  }
  return (await response.json()) as T;
}

export function loginRequest(credentials: LoginRequest): Promise<LoginResponse> {
  return api<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function fetchHealth(): Promise<HealthResponse> {
  return api<HealthResponse>("/health");
}

export interface AlertsParams {
  day: number;
  model: ModelName;
  at?: string;
}

export function fetchAlerts(params: AlertsParams, signal?: AbortSignal): Promise<AlertsResponse> {
  const query = new URLSearchParams({
    day: String(params.day),
    model: params.model,
  });
  if (params.at) {
    query.set("at", params.at);
  }
  return api<AlertsResponse>(`/alerts?${query.toString()}`, { signal });
}

export function fetchAccount(accountId: string, signal?: AbortSignal): Promise<AccountResponse> {
  return api<AccountResponse>(`/accounts/${encodeURIComponent(accountId)}`, { signal });
}

export function fetchAccountGraph(
  accountId: string,
  hops = 2,
  signal?: AbortSignal,
): Promise<AccountGraphResponse> {
  return api<AccountGraphResponse>(`/accounts/${encodeURIComponent(accountId)}/graph?hops=${hops}`, {
    signal,
  });
}

export function switchLevel(level: number): Promise<SwitchLevelResponse> {
  return api<SwitchLevelResponse>("/admin/level", {
    method: "POST",
    body: JSON.stringify({ level }),
  });
}

export function resetCases(): Promise<ResetCasesResponse> {
  return api<ResetCasesResponse>("/admin/reset", {
    method: "POST",
  });
}

export type TraceRule = "fifo" | "proportional";

export function postTrace(
  complaintId: string,
  rule: TraceRule,
  signal?: AbortSignal,
): Promise<TraceResponse> {
  return api<TraceResponse>("/trace", {
    method: "POST",
    body: JSON.stringify({ complaint_id: complaintId, rule }),
    signal,
  });
}

export async function freezeAccount(accountId: string): Promise<void> {
  await api<unknown>(`/cases/${encodeURIComponent(accountId)}/action`, {
    method: "POST",
    body: JSON.stringify({ action: "freeze" }),
  });
}

export type TraceExportFormat = "csv" | "pdf";

/** Download a trace export with the login token and save it as a file. */
export async function downloadTraceExport(
  traceId: string,
  format: TraceExportFormat,
): Promise<void> {
  const headers = new Headers();
  if (authToken) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }
  const response = await fetch(
    `${API_URL}/trace/${encodeURIComponent(traceId)}/export?format=${format}`,
    { headers },
  );
  if (!response.ok) {
    let rawDetail: unknown;
    try {
      rawDetail = ((await response.json()) as { detail?: unknown }).detail;
    } catch {
      // Ignore non-JSON error bodies.
    }
    handleErrorStatus(
      response.status,
      "/trace/export",
      formatErrorDetail(rawDetail, response.status),
    );
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `trace-${traceId}.${format}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}