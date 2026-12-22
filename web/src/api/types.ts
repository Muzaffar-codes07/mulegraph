export type Role = "investigator" | "admin";

export type ModelName = "mulegraph" | "per_account" | "rules";

export type CaseStatus = "NEW" | "FROZEN" | "FALSE";

export type BankId = "A" | "B" | "C" | "D" | "E" | "F" | "G" | "H";

export type Persona =
  | "student"
  | "salaried"
  | "shopkeeper"
  | "elderly"
  | "merchant"
  | "cash_sink";

export type CaseActionType = "freeze" | "false_alarm" | "note" | "reopen";

export type TraceRule = "fifo" | "proportional";

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  role: Role;
  name: string;
}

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

export interface HealthResponse {
  status: string;
  level: number | null;
}

export interface AccountReason {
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

export interface AccountDetailResponse {
  account_id: string;
  bank: BankId;
  persona: Persona;
  opened_at: string;
  balance_paise: number;
  score: number;
  status: CaseStatus;
  reasons: AccountReason[];
  recent_payments: RecentPayment[];
}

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

export interface CaseActionRequest {
  action: CaseActionType;
  note?: string;
}

export interface CaseResponse {
  case_id: number;
  account_id: string;
  status: CaseStatus;
  assigned_to: string | null;
  notes: string[];
  created_at: string;
  updated_at: string;
}

export interface AuditEntry {
  user: string;
  action: string;
  ts: string;
  detail: {
    note?: string;
    from_status?: CaseStatus;
    to_status?: CaseStatus;
  };
}

export interface ComplaintItem {
  complaint_id: string;
  victim_account: string;
  amount_paise: number;
  reported_at: string;
}

export interface TraceRequest {
  complaint_id: string;
  rule: TraceRule;
}

export interface TraceNode {
  id: string;
  label: string;
  hop: number;
}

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

export interface DetectionMetricRow {
  model: ModelName;
  level?: number;
  pr_auc: number;
  caught_24h: number;
  caught_end: number;
  delay_median_h: number;
}

export interface ExperimentDetectionResult {
  exp: string;
  level: number | null;
  run_id: string;
  rows: DetectionMetricRow[];
}

export interface TraceMetricRow {
  rule: TraceRule;
  accuracy: number;
  recoverable_found_paise: number;
  median_trace_ms: number;
}

export interface GoldenHourRow {
  delay_hours: number;
  recoverable_paise: number;
  recovery_share: number;
}

export interface BlindSpotRow {
  view: "central" | "per_bank";
  model: ModelName;
  caught_24h: number;
  pr_auc: number;
  rings_unseen_by_any_single_bank?: number;
}

export interface ResultsResponse {
  e1: ExperimentDetectionResult;
  e2: ExperimentDetectionResult;
  e3: {
    exp: string;
    level: number;
    run_id: string;
    rows: TraceMetricRow[];
  };
  e3b: {
    exp: string;
    level: number;
    run_id: string;
    rows: GoldenHourRow[];
  };
  e4: {
    exp: string;
    level: number;
    run_id: string;
    rows: BlindSpotRow[];
  };
  e5: {
    exp: string;
    dataset: string;
    run_id: string;
    rows: { model: ModelName; pr_auc: number }[];
  };
}

export interface RevealResponse {
  mules: string[];
}

export interface AdminLevelRequest {
  level: number;
}

export interface AdminLevelResponse {
  level: number;
}

export interface AdminResetResponse {
  cases_deleted: number;
  audit_deleted: number;
}
