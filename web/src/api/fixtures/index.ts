import accountSamples from "./account_samples.json";
import alertsDay34Mulegraph from "./alerts_day34_mulegraph.json";
import alertsDay34PerAccount from "./alerts_day34_per_account.json";
import alertsDay34Rules from "./alerts_day34_rules.json";
import auditSample from "./audit_sample.json";
import authFixture from "./auth.json";
import complaintsFixture from "./complaints.json";
import graphA010482 from "./graph_A010482.json";
import resultsFixture from "./results.json";
import revealDay34Fixture from "./reveal_day34.json";
import traceSample from "./trace_sample.json";
import type {
  AccountDetailResponse,
  AccountGraphResponse,
  AlertItem,
  AlertsResponse,
  AuditEntry,
  BankId,
  ComplaintItem,
  GraphEdge,
  GraphNode,
  ModelName,
  ResultsResponse,
  RevealResponse,
  Role,
  TraceResponse,
  TraceRule,
} from "../types";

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

const ACCOUNT_SAMPLES = accountSamples as Record<string, AccountDetailResponse>;
const AUDIT_SAMPLES = auditSample as Record<string, AuditEntry[]>;
const GRAPH_A010482 = graphA010482 as AccountGraphResponse;

export const MOCK_COMPLAINTS = complaintsFixture as ComplaintItem[];
export const MOCK_TRACES = traceSample as Record<TraceRule, TraceResponse>;
export const MOCK_RESULTS = resultsFixture as ResultsResponse;
export const MOCK_REVEAL_DAY34 = revealDay34Fixture as RevealResponse;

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
  const reordered: AlertItem[] = template.items.map((item, idx) => {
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

const BANKS: BankId[] = ["A", "B", "C", "D", "E", "F", "G", "H"];

function hashAccountId(accountId: string): number {
  let hash = 0;
  for (let i = 0; i < accountId.length; i++) {
    hash = (hash * 31 + accountId.charCodeAt(i)) >>> 0;
  }
  return hash;
}

export function getMockAccountDetail(accountId: string): AccountDetailResponse | null {
  const exact = ACCOUNT_SAMPLES[accountId];
  if (exact) {
    return exact;
  }
  const alertMatch = BASE_ALERTS.mulegraph.items.find((item) => item.account_id === accountId);
  const seed = hashAccountId(accountId);
  if (!alertMatch && !/^A\d{6}$/.test(accountId)) {
    return null;
  }

  const bank = alertMatch?.bank ?? BANKS[seed % BANKS.length]!;
  const persona = alertMatch?.persona ?? "salaried";
  const score = alertMatch?.score ?? Number((0.18 + (seed % 55) / 100).toFixed(2));
  const status = alertMatch?.status ?? "NEW";
  const topReason =
    alertMatch?.top_reason ??
    "Observed cross-bank pass-through activity in the 7-day look-back window";

  const cp1 = `A${String(10000 + (seed % 8000)).padStart(6, "0")}`;
  const cp2 = `A${String(11000 + ((seed * 3) % 8000)).padStart(6, "0")}`;
  const cp3 = `A${String(12000 + ((seed * 7) % 8000)).padStart(6, "0")}`;

  return {
    account_id: accountId,
    bank,
    persona,
    opened_at: "2026-03-18T11:30:00",
    balance_paise: 125000 + (seed % 900) * 1000,
    score,
    status,
    reasons: [
      { text: topReason, feature: "network_pattern", value: score, shap: 0.34 },
      {
        text: "Forwarded 88% of incoming funds within 34 minutes of receipt",
        feature: "pass_through_24h",
        value: 0.88,
        shap: 0.24,
      },
      {
        text: "79% of counterparties in the last 7 days are at other banks",
        feature: "cross_bank_share_7d",
        value: 0.79,
        shap: 0.16,
      },
    ],
    recent_payments: [
      {
        txn_id: 910000 + (seed % 5000),
        ts: "2026-07-04T21:10:00",
        direction: "out",
        counterparty: cp1,
        amount_paise: 4200000,
      },
      {
        txn_id: 909800 + (seed % 5000),
        ts: "2026-07-04T20:38:00",
        direction: "in",
        counterparty: cp2,
        amount_paise: 2600000,
      },
      {
        txn_id: 909600 + (seed % 5000),
        ts: "2026-07-04T19:50:00",
        direction: "in",
        counterparty: cp3,
        amount_paise: 2100000,
      },
    ],
  };
}

export function getMockAccountGraph(accountId: string): AccountGraphResponse | null {
  if (accountId === "A010482") {
    return GRAPH_A010482;
  }
  const detail = getMockAccountDetail(accountId);
  if (!detail) {
    return null;
  }

  const seed = hashAccountId(accountId);
  const nodes: GraphNode[] = [
    {
      id: accountId,
      bank: detail.bank,
      score: detail.score,
      status: detail.status,
      center: true,
    },
  ];
  const edges: GraphEdge[] = [];
  const added = new Set<string>([accountId]);

  detail.recent_payments.forEach((pmt, idx) => {
    if (!added.has(pmt.counterparty)) {
      added.add(pmt.counterparty);
      const isCashSink = pmt.counterparty.startsWith("CASH_");
      nodes.push({
        id: pmt.counterparty,
        bank: isCashSink
          ? (pmt.counterparty.slice(-1) as BankId)
          : BANKS[(seed + idx + 1) % BANKS.length]!,
        score: isCashSink ? 0.0 : Number((0.25 + ((seed + idx * 17) % 68) / 100).toFixed(2)),
        status: "NEW",
        center: false,
      });
    }
    edges.push({
      src: pmt.direction === "in" ? pmt.counterparty : accountId,
      dst: pmt.direction === "in" ? accountId : pmt.counterparty,
      count: 1 + (idx % 2),
      amount_paise: pmt.amount_paise,
      last_ts: pmt.ts,
    });

    // Add 2-hop neighbors around each 1-hop counterparty
    for (let h = 0; h < 3; h++) {
      const hop2Id = `A${String(30000 + ((seed + idx * 13 + h * 7) % 9000)).padStart(6, "0")}`;
      if (!added.has(hop2Id)) {
        added.add(hop2Id);
        nodes.push({
          id: hop2Id,
          bank: BANKS[(seed + idx + h + 2) % BANKS.length]!,
          score: Number((0.12 + ((seed + h * 19) % 75) / 100).toFixed(2)),
          status: h === 0 && detail.score > 0.8 ? "FROZEN" : "NEW",
          center: false,
        });
      }
      edges.push({
        src: pmt.direction === "in" ? hop2Id : pmt.counterparty,
        dst: pmt.direction === "in" ? pmt.counterparty : hop2Id,
        count: 1,
        amount_paise: Math.round(pmt.amount_paise * 0.45),
        last_ts: pmt.ts,
      });
    }
  });

  return { nodes, edges };
}

export function getMockCaseAudit(accountId: string): AuditEntry[] {
  const exact = AUDIT_SAMPLES[accountId];
  if (exact) {
    return exact;
  }
  const detail = getMockAccountDetail(accountId);
  if (!detail) {
    return [];
  }
  return [
    {
      user: "system",
      action: "ALERT_CREATED",
      ts: "2026-07-04T21:00:00",
      detail: {
        to_status: detail.status,
        note: `Account ${accountId} entered daily queue (score ${detail.score.toFixed(2)})`,
      },
    },
  ];
}
