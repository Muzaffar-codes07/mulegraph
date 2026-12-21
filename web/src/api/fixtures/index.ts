import alertsDay34Mulegraph from "./alerts_day34_mulegraph.json";
import alertsDay34PerAccount from "./alerts_day34_per_account.json";
import alertsDay34Rules from "./alerts_day34_rules.json";
import authFixture from "./auth.json";
import type { AlertItem, AlertsResponse, ModelName, Role } from "../types";

export interface MockUser {
  username: string;
  password: string;
  access_token: string;
  role: Role;
  name: string;
}

export const MOCK_USERS = authFixture.users as MockUser[];

const BASE_ALERTS: Record<ModelName, AlertsResponse> = {
  mulegraph: alertsDay34Mulegraph as AlertsResponse,
  per_account: alertsDay34PerAccount as AlertsResponse,
  rules: alertsDay34Rules as AlertsResponse,
};

function formatDayTimestamp(day: number, at?: string): string {
  if (at) {
    return at;
  }
  // Simulated days start on 2026-06-01 (Day 1 -> 2026-06-01, Day 34 -> 2026-07-04).
  const base = new Date(Date.UTC(2026, 5, 1));
  base.setUTCDate(base.getUTCDate() + (day - 1));
  const yyyy = base.getUTCFullYear();
  const mm = String(base.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(base.getUTCDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}T23:00:00`;
}

export function getMockAlerts(day: number, model: ModelName, at?: string): AlertsResponse {
  const template = BASE_ALERTS[model];
  if (day === 34 && !at) {
    return template;
  }
  // For other test-window days, shift ranks slightly so changing day visibly updates the queue.
  const shift = ((day - 34) * 3 + 50) % template.items.length;
  const reordered: AlertItem[] = template.items
    .map((item, idx) => {
      const source = template.items[(idx + shift) % template.items.length]!;
      return {
        ...source,
        rank: idx + 1,
        score: item.score,
      };
    });
  return {
    day,
    at: formatDayTimestamp(day, at),
    items: reordered,
  };
}
