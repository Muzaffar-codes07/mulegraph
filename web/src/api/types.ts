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
