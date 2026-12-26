import { describe, expect, it } from "vitest";
import type {
  AccountGraphResponse,
  AccountResponse,
  AlertsResponse,
  AuditResponse,
  ComplaintsResponse,
  ResultRow,
  ResultsResponse,
  TraceResponse,
} from "../types";
import account from "./account.json";
import graph from "./account_graph.json";
import alerts from "./alerts.json";
import history from "./case_history.json";
import complaints from "./complaints.json";
import results from "./results.json";
import trace from "./trace.json";

// A check for each type. The compiler makes a check list exactly the fields of its type,
// with matching value types, and the tests run the checks on the JSON.
type Check<T> = (value: unknown) => value is T;

const str: Check<string> = (v): v is string => typeof v === "string" && v.length > 0;
const num: Check<number> = (v): v is number => Number.isFinite(v);
const int: Check<number> = (v): v is number => Number.isSafeInteger(v);
const bool: Check<boolean> = (v): v is boolean => typeof v === "boolean";
const time: Check<string> = (v): v is string =>
  typeof v === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(v);

function oneOf<const T extends string>(...options: T[]): Check<T> {
  return (v): v is T => options.includes(v as T);
}

function optional<T>(check: Check<T>): Check<T | undefined> {
  return (v): v is T | undefined => v === undefined || check(v);
}

function list<T>(check: Check<T>): Check<T[]> {
  return (v): v is T[] => Array.isArray(v) && v.every(check);
}

function object<T>(fields: { [K in keyof T]-?: Check<T[K]> }): Check<T> {
  const checks = Object.entries(fields) as [string, Check<unknown>][];
  return (v): v is T => {
    if (typeof v !== "object" || v === null) return false;
    const record = v as Record<string, unknown>;
    const extra = Object.keys(record).filter((key) => !(key in fields));
    const wrong = checks.filter(([key, check]) => !check(record[key])).map(([key]) => key);
    if (extra.length || wrong.length) {
      throw new Error(`bad fields [${wrong}], extra fields [${extra}] in ${JSON.stringify(v)}`);
    }
    return true;
  };
}

const bank = oneOf("A", "B", "C", "D", "E", "F", "G", "H");
const persona = oneOf("student", "salaried", "shopkeeper", "elderly", "merchant", "cash_sink");
const status = oneOf("NEW", "FROZEN", "FALSE");
const model = oneOf("mulegraph", "per_account", "rules");

const alertsCheck = object<AlertsResponse>({
  day: int,
  at: time,
  items: list(
    object({
      rank: int,
      account_id: str,
      bank,
      persona,
      score: num,
      status,
      top_reason: str,
    }),
  ),
});

const accountCheck = object<AccountResponse>({
  account_id: str,
  bank,
  persona,
  opened_at: time,
  balance_paise: int,
  score: num,
  status,
  reasons: list(object({ text: str, feature: str, value: num, shap: num })),
  recent_payments: list(
    object({
      txn_id: int,
      ts: time,
      direction: oneOf("in", "out"),
      counterparty: str,
      amount_paise: int,
    }),
  ),
});

const graphCheck = object<AccountGraphResponse>({
  nodes: list(object({ id: str, bank, score: num, status, center: bool })),
  edges: list(object({ src: str, dst: str, count: int, amount_paise: int, last_ts: time })),
});

const historyCheck: Check<AuditResponse> = list(
  object({
    user: str,
    action: oneOf("freeze", "false_alarm", "note", "reopen"),
    ts: time,
    detail: object({ note: optional(str) }),
  }),
);

const complaintsCheck: Check<ComplaintsResponse> = list(
  object({ complaint_id: str, victim_account: str, amount_paise: int, reported_at: time }),
);

const traceCheck = object<TraceResponse>({
  trace_id: str,
  as_of: time,
  stolen_paise: int,
  lost_to_cashout_paise: int,
  untraced_paise: int,
  nodes: list(object({ id: str, label: str, hop: int })),
  links: list(object({ source: str, target: str, amount_paise: int })),
  freeze_list: list(
    object({ account_id: str, bank, tainted_held_paise: int, recoverable_paise: int }),
  ),
});

const rowFields = { model, pr_auc: num, caught_24h: num, caught_end: num, delay_median_h: num };
const resultsCheck = object<ResultsResponse>({
  e1: object({ exp: str, level: int, run_id: str, rows: list(object<ResultRow>(rowFields)) }),
  e2: object({ exp: str, run_id: str, rows: list(object({ level: int, ...rowFields })) }),
});

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0);

describe("each fixture matches its type", () => {
  it.each([
    ["alerts", alertsCheck, alerts],
    ["account", accountCheck, account],
    ["account_graph", graphCheck, graph],
    ["case_history", historyCheck, history],
    ["complaints", complaintsCheck, complaints],
    ["trace", traceCheck, trace],
    ["results", resultsCheck, results],
  ] as [string, Check<unknown>, unknown][])("%s", (_name, check, fixture) => {
    expect(check(fixture)).toBe(true);
  });
});

describe("the fixtures tell one story", () => {
  // The tests above check the shapes, so a cast is enough here.
  const queue = alerts as AlertsResponse;
  const detail = account as AccountResponse;
  const around = graph as AccountGraphResponse;
  const money = trace as TraceResponse;
  const byId = new Map(queue.items.map((item) => [item.account_id, item]));

  it("has a queue of 50 accounts, riskiest first", () => {
    const oneToFifty = Array.from({ length: 50 }, (_, i) => i + 1);
    expect(queue.items.map((item) => item.rank)).toEqual(oneToFifty);
    expect(byId.size).toBe(50);
    const scores = queue.items.map((item) => item.score);
    expect(scores).toEqual([...scores].sort((a, b) => b - a));
  });

  it("shows the top alert on the account page", () => {
    const top = queue.items[0];
    expect(detail).toMatchObject({
      account_id: top?.account_id,
      bank: top?.bank,
      persona: top?.persona,
      score: top?.score,
      status: top?.status,
    });
    expect(detail.reasons[0]?.text).toBe(top?.top_reason);
    const times = detail.recent_payments.map((p) => p.ts);
    expect(times).toEqual([...times].sort().reverse());
  });

  it("draws a 100-node graph within 2 hops of that account", () => {
    const ids = new Set(around.nodes.map((n) => n.id));
    expect(ids.size).toBe(100);
    expect(around.nodes.filter((n) => n.center).map((n) => n.id)).toEqual([detail.account_id]);
    expect(around.edges.every((e) => ids.has(e.src) && ids.has(e.dst))).toBe(true);

    const reached = new Set([detail.account_id]);
    for (let hop = 0; hop < 2; hop++) {
      const from = new Set(reached);
      for (const e of around.edges) {
        if (from.has(e.src)) reached.add(e.dst);
        if (from.has(e.dst)) reached.add(e.src);
      }
    }
    expect(reached.size).toBe(ids.size);

    for (const n of around.nodes) {
      const row = byId.get(n.id);
      if (row) expect(n).toMatchObject({ bank: row.bank, score: row.score, status: row.status });
    }
  });

  it("adds the account's payments up to the same totals on the graph", () => {
    for (const direction of ["in", "out"] as const) {
      const payments = detail.recent_payments.filter((p) => p.direction === direction);
      const edges = around.edges.filter(
        (e) => (direction === "in" ? e.dst : e.src) === detail.account_id,
      );
      expect(sum(edges.map((e) => e.amount_paise))).toBe(sum(payments.map((p) => p.amount_paise)));
      expect(sum(edges.map((e) => e.count))).toBe(payments.length);
    }
  });

  it("accounts for every stolen paisa in the trace", () => {
    const complaint = (complaints as ComplaintsResponse).find((c) => c.reported_at === money.as_of);
    expect(money.stolen_paise).toBe(complaint?.amount_paise);
    const held = sum(money.freeze_list.map((row) => row.tainted_held_paise));
    expect(held + money.lost_to_cashout_paise + money.untraced_paise).toBe(money.stolen_paise);

    const hops = new Map(money.nodes.map((n) => [n.id, n.hop]));
    expect(Math.max(...hops.values())).toBeLessThanOrEqual(4);
    expect(money.links.every((l) => hops.has(l.source) && hops.has(l.target))).toBe(true);
  });

  it("lists only accounts that still hold stolen money", () => {
    const sent = (id: string) =>
      sum(money.links.filter((l) => l.source === id).map((l) => l.amount_paise));
    const got = (id: string) =>
      sum(money.links.filter((l) => l.target === id).map((l) => l.amount_paise));
    for (const row of money.freeze_list) {
      expect(row.account_id).not.toMatch(/^CASH_/);
      expect(row.recoverable_paise).toBeLessThanOrEqual(row.tainted_held_paise);
      expect(row.tainted_held_paise).toBeLessThanOrEqual(got(row.account_id) - sent(row.account_id));
    }
  });
});
