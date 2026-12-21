import type { BankId, ModelName, Persona } from "../api/types";

export const rupees = (paise: number): string =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(paise / 100);

export function formatBank(bank: BankId): string {
  return `Bank ${bank}`;
}

const PERSONA_LABELS: Record<Persona, string> = {
  student: "Student",
  salaried: "Salaried",
  shopkeeper: "Shopkeeper",
  elderly: "Elderly",
  merchant: "Merchant",
  cash_sink: "Cash Sink",
};

export function formatPersona(persona: Persona): string {
  return PERSONA_LABELS[persona];
}

export function formatScore(score: number): string {
  return score.toFixed(2);
}

export function formatSimTime(iso: string): string {
  return iso.replace("T", " ").slice(0, 16);
}

export const MODEL_LABELS: Record<ModelName, string> = {
  mulegraph: "MuleGraph (GraphSAGE + XGBoost)",
  per_account: "Per-account XGBoost",
  rules: "Rules baseline",
};
