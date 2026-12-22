import type {
  AccountDetailResponse,
  AccountGraphResponse,
  AlertsResponse,
  AuditEntry,
  HealthResponse,
  LoginRequest,
  LoginResponse,
  ModelName,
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
      const detail =
        typeof res.body === "object" && res.body !== null && "detail" in res.body
          ? String((res.body as { detail: unknown }).detail)
          : `Request failed with status ${res.status}`;
      if (res.status === 401 && path !== "/auth/login") {
        unauthorizedHandler?.();
      }
      throw new ApiError(res.status, detail);
    }
    return res.body as T;
  }

  const response = await fetch(`${API_URL}${path}`, requestInit);
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      if (errBody.detail) {
        detail = String(errBody.detail);
      }
    } catch {
      // Ignore non-JSON error bodies.
    }
    if (response.status === 401 && path !== "/auth/login") {
      unauthorizedHandler?.();
    }
    throw new ApiError(response.status, detail);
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

export function fetchAlerts(day: number, model: ModelName, at?: string): Promise<AlertsResponse> {
  const params = new URLSearchParams({ day: String(day), model });
  if (at) {
    params.set("at", at);
  }
  return api<AlertsResponse>(`/alerts?${params.toString()}`);
}

export function fetchAccountDetail(accountId: string, at?: string): Promise<AccountDetailResponse> {
  const params = new URLSearchParams();
  if (at) {
    params.set("at", at);
  }
  const qs = params.toString();
  return api<AccountDetailResponse>(`/accounts/${encodeURIComponent(accountId)}${qs ? `?${qs}` : ""}`);
}

export function fetchAccountGraph(
  accountId: string,
  hops = 2,
  at?: string,
): Promise<AccountGraphResponse> {
  const params = new URLSearchParams({ hops: String(hops) });
  if (at) {
    params.set("at", at);
  }
  return api<AccountGraphResponse>(
    `/accounts/${encodeURIComponent(accountId)}/graph?${params.toString()}`,
  );
}

export function fetchCaseAudit(accountId: string): Promise<AuditEntry[]> {
  return api<AuditEntry[]>(`/cases/${encodeURIComponent(accountId)}/audit`);
}
