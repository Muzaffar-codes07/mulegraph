// What each screen gets from the API, with the field names from #103.
// Money is integer paise. Times are simulated IST with no timezone, such as "2026-07-04T23:10:00".

export type Role = "investigator" | "admin";

// POST /auth/login
export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  role: Role;
  name: string;
}

// GET /health
export interface HealthResponse {
  status: string;
  level: number | null;
}
export type BankId = "A" | "B" | "C" | "D" | "E" | "F" | "G" | "H";
export type Persona = "student" | "salaried" | "shopkeeper" | "elderly" | "merchant" | "cash_sink";
export type CaseStatus = "NEW" | "FROZEN" | "FALSE";
export type CaseAction = "freeze" | "false_alarm" | "note" | "reopen";
export type ModelName = "mulegraph" | "per_account" | "rules";

// GET /alerts
export interface AlertItem {
  rank: number;
  account_id: string;
  bank: BankId;
  persona: Persona;
  score: number;
  status: CaseStatus;
  top_reason: string;
}

export interface AlertsResponse {
  day: number;
  at: string;
  items: AlertItem[];
}

// GET /accounts/{id}
export interface Reason {
  text: string;
  feature: string;
  value: number;
  shap: number;
}

export interface RecentPayment {
  txn_id: number;
  ts: string;
  direction: "in" | "out";
  counterparty: string;
  amount_paise: number;
}

export interface AccountResponse {
  account_id: string;
  bank: BankId;
  persona: Persona;
  opened_at: string;
  balance_paise: number;
  score: number;
  status: CaseStatus;
  reasons: Reason[];
  recent_payments: RecentPayment[];
}

// GET /accounts/{id}/graph
export interface GraphNode {
  id: string;
  bank: BankId;
  score: number;
  status: CaseStatus;
  center: boolean;
}

export interface GraphEdge {
  src: string;
  dst: string;
  count: number;
  amount_paise: number;
  last_ts: string;
}

export interface AccountGraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

// GET /cases/{account_id}/audit, oldest first
export interface AuditEntry {
  user: string;
  action: CaseAction;
  ts: string;
  detail: { note?: string };
}

export type AuditResponse = AuditEntry[];

// GET /complaints
export interface Complaint {
  complaint_id: string;
  victim_account: string;
  amount_paise: number;
  reported_at: string;
}

export type ComplaintsResponse = Complaint[];

// POST /trace
export interface TraceNode {
  id: string;
  label: string;
  hop: number;
}

/** amount_paise is the stolen part of the payment, not the whole payment. */
export interface TraceLink {
  source: string;
  target: string;
  amount_paise: number;
}

export interface FreezeRow {
  account_id: string;
  bank: BankId;
  tainted_held_paise: number;
  recoverable_paise: number;
}

export interface TraceResponse {
  trace_id: string;
  as_of: string;
  stolen_paise: number;
  lost_to_cashout_paise: number;
  untraced_paise: number;
  nodes: TraceNode[];
  links: TraceLink[];
  freeze_list: FreezeRow[];
}

// GET /results. E3 to E5 are added when their shapes are settled.
export interface ResultRow {
  model: ModelName;
  pr_auc: number;
  caught_24h: number;
  caught_end: number;
  delay_median_h: number;
}

export interface LevelResultRow extends ResultRow {
  level: number;
}

export interface ResultsResponse {
  e1: { exp: string; level: number; run_id: string; rows: ResultRow[] };
  e2: { exp: string; run_id: string; rows: LevelResultRow[] };
}
