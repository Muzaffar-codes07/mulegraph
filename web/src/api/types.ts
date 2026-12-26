export type Role = "investigator" | "admin";

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  role: Role;
  name: string;
}

export interface HealthResponse {
  status: string;
  level: number | null;
}
