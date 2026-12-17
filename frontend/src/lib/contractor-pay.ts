import { api } from "./api";

export type PayRow = {
  id: string;
  type:
    | "pay"
    | "tip"
    | "adjustment"
    | "supplies_deduction"
    | "restock_deduction"
    | "car_rental_deduction"
    | "other_deduction";
  date: string;
  week_start: string;
  week_paid: boolean;
  status: "active" | "void";
  contractor_id: string;
  contractor_name: string;
  visit_id?: string | null;
  jobber_visit_id?: string | null;
  client_name?: string;
  job_title?: string;
  visit_status?: string;
  headcount?: number;
  team?: string[];
  visit_amount?: string;
  discount_share?: string;
  calculated_amount: string;
  amount_paid: string;
  pay_rule: "percent" | "fixed" | "override" | "manual" | null;
  changed_by?: string | null;
  reason?: string;
  note?: string;
  override_id?: string | null;
  deduction_id?: string;
  flags: string[];
};

export type ContractorTotal = {
  contractor_id: string;
  contractor_name: string;
  visits: number;
  pay: string;
  tips: string;
  deductions: string;
  adjustments: string;
  total: string;
  hours?: string;
  hourly_rate?: string | null;
};

export type PayWeek = {
  week_start: string;
  week_end: string;
  pay_day: string;
  paid: boolean;
  paid_at: string | null;
  paid_by: string | null;
  can_edit: boolean;
  week_over: boolean;
  rules: string;
  summary: { total_paid: string; by_type: Record<string, string>; by_contractor: ContractorTotal[] };
  rows: PayRow[];
  contractors: {
    id: string;
    name: string;
    status: string;
    percent: string | null;
    supplies_deduction: string | null;
  }[];
};

export type ClientRule = {
  id: string;
  client_jobber_id: string;
  client_name: string;
  rule: "percent" | "fixed";
  fixed_amount: string | null;
  note: string;
  changed_by: string | null;
  updated_at: string;
};

export type ClientRules = {
  rules: ClientRule[];
  clients: { client_jobber_id: string; client_name: string; visits: number }[];
};

export type PayLogEntry = {
  at: string;
  by: string | null;
  action: string;
  detail: Record<string, unknown>;
};

export const fetchPayWeek = (week?: string) =>
  api<PayWeek>(`/contractor-pay/${week ? `?week=${week}` : ""}`);

export const markWeekPaid = (weekStart: string) =>
  api(`/contractor-pay/weeks/${weekStart}/paid/`, { method: "POST" });

export type PayEmailStatus = {
  contractor_id: string;
  contractor_name: string;
  email: string;
  total: string;
  sent_at: string | null;
  sent_by: string | null;
  sent_to: string | null;
  last_failed: boolean;
};

export type PayEmails = { week_start: string; from: string; contractors: PayEmailStatus[] };

export type PayEmailPreview = { to: string; from: string; subject: string; html: string };

export const fetchPayEmails = (weekStart: string) =>
  api<PayEmails>(`/contractor-pay/weeks/${weekStart}/emails/`);

export const previewPayEmail = (weekStart: string, contractorId: string) =>
  api<PayEmailPreview>(`/contractor-pay/weeks/${weekStart}/emails/${contractorId}/`);

export const sendPayEmail = (weekStart: string, contractorId: string, test = false) =>
  api(`/contractor-pay/weeks/${weekStart}/emails/${contractorId}/`, { method: "POST", body: { test } });

export const fetchClientRules =() => api<ClientRules>("/contractor-pay/client-rules/");

export const saveClientRule = (body: {
  client_jobber_id: string;
  rule: "percent" | "fixed";
  fixed_amount?: string;
  note?: string;
}) => api("/contractor-pay/client-rules/", { method: "POST", body });

export const deleteClientRule = (id: string) =>
  api(`/contractor-pay/client-rules/${id}/`, { method: "DELETE" });

export const saveOverride = (body: {
  visit_id: string;
  contractor_id: string;
  amount: string;
  reason: string;
}) => api("/contractor-pay/overrides/", { method: "POST", body });

export const deleteOverride = (id: string) =>
  api(`/contractor-pay/overrides/${id}/`, { method: "DELETE" });

export type DeductionKind = "restock" | "car_rental" | "other";

export const DEDUCTION_KIND_LABELS: Record<DeductionKind, string> = {
  restock: "Restock",
  car_rental: "Car rental",
  other: "Other",
};

export const addRestock = (
  body:
    | { contractor_id: string; kind: "restock" | "other"; amount: string; date: string; note: string }
    | {
        contractor_id: string;
        kind: "car_rental";
        unit: "day" | "week";
        quantity: number;
        rate: string;
        date: string;
        note: string;
      },
) => api("/contractor-pay/restocks/", { method: "POST", body });

export const deleteRestock = (id: string) =>
  api(`/contractor-pay/restocks/${id}/`, { method: "DELETE" });

export const fetchPayLog = () => api<PayLogEntry[]>("/contractor-pay/log/");

export const FLAG_LABELS: Record<string, string> = {
  missing_percent: "No % set",
  amount_needs_review: "Price needs review",
  discount_exceeds_price: "Discount over price",
  estimate: "Not invoiced yet",
  not_completed: "Not completed",
  no_price: "No price",
};

export const RULE_LABELS: Record<string, string> = {
  percent: "%",
  fixed: "Fixed",
  override: "Override",
  manual: "Manual",
};

export const TYPE_LABELS: Record<PayRow["type"], string> = {
  pay: "Pay",
  tip: "Tip",
  adjustment: "Late adjustment",
  supplies_deduction: "Supplies",
  restock_deduction: "Restock",
  car_rental_deduction: "Car rental",
  other_deduction: "Deduction",
};

export type ContractorEarnings = {
  /** pay + tips + adjustments − deductions, by contractor id */
  earnings: Record<string, number>;
  /** tips only, by contractor id (already included in earnings) */
  tips: Record<string, number>;
};

/** Contractor earnings for the dashboard, same as the Contractor Pay totals.
 * Admins get everyone; a contractor gets only their own. Dates are YYYY-MM-DD. */
export async function fetchContractorEarnings(from?: string, to?: string): Promise<ContractorEarnings> {
  const q = new URLSearchParams();
  if (from) q.set("from", from);
  if (to) q.set("to", to);
  const qs = q.toString();
  const data = await api<{ by_contractor: Record<string, string>; tips_by_contractor?: Record<string, string> }>(
    `/contractor-pay/earnings/${qs ? `?${qs}` : ""}`,
  );
  const nums = (m: Record<string, string> | undefined) =>
    Object.fromEntries(Object.entries(m ?? {}).map(([id, v]) => [id, Number(v)]));
  return { earnings: nums(data.by_contractor), tips: nums(data.tips_by_contractor) };
}
