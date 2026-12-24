import authFixture from "./fixtures/auth.json";
import type { HealthResponse, LoginRequest, LoginResponse, Role } from "./types";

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

  return { status: 404, body: { detail: `Mock route not implemented: ${method} ${url.pathname}` } };
}
