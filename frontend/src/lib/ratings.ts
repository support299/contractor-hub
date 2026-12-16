import { api } from "./api";

export type RatingKind = "team_leader" | "technician" | "trainee" | "manager";
export type RatingPeriod = "day" | "week" | "month";

export type RatingTodo = {
  ratee_id: string;
  ratee_name: string;
  ratee_position: string;
  kind: RatingKind;
  kind_label: string;
  period: RatingPeriod;
  period_start: string;
  period_label: string;
  note: string;
  current: boolean;
  done: boolean;
  categories: { id: string; name: string; description: string }[];
};

export type RatingsHome = {
  has_profile: boolean;
  can_rate: boolean;
  is_team_leader: boolean;
  is_admin: boolean;
  todo: RatingTodo[];
};

export type RatingSummary = {
  count: number;
  overall: string | null;
  categories: { name: string; average: string | null; count: number }[];
};

export type RatingEntry = {
  id: string;
  kind: RatingKind;
  kind_label: string;
  period: RatingPeriod;
  period_label: string;
  period_start: string;
  scores: { name: string; score: number }[];
  comment: string;
  created_at?: string;
  rater_name?: string;
};

export type RatingTrendPoint = {
  week_start: string;
  label: string;
  overall: string | null;
  categories: Record<string, string | null>;
};

export type RatingResults = {
  user_id: string;
  name: string;
  position: string;
  from: string;
  to: string;
  summary: RatingSummary;
  trend: RatingTrendPoint[];
  ratings: RatingEntry[];
};

export type OverviewPerson = RatingSummary & { user_id: string; name: string; position: string };

export type RatingSettings = {
  manager_id: string | null;
  frequencies: Record<RatingKind, RatingPeriod[]>;
  kinds: { id: RatingKind; label: string }[];
  categories: { id?: string; name: string; description: string; applies_to: RatingKind[]; active: boolean }[];
  employees: { id: string; name: string; position: string }[];
};

const range = (from?: string, to?: string) => {
  const q = new URLSearchParams();
  if (from) q.set("from", from);
  if (to) q.set("to", to);
  const s = q.toString();
  return s ? `?${s}` : "";
};

export const fetchRatingsHome = () => api<RatingsHome>("/ratings/");

export const submitRating = (body: {
  ratee_id: string;
  kind: RatingKind;
  period: RatingPeriod;
  period_start: string;
  scores: Record<string, number>;
  comment: string;
}) => api<{ id: string }>("/ratings/", { method: "POST", body });

export const fetchMyRatings = (from?: string, to?: string) =>
  api<RatingResults>(`/ratings/mine/${range(from, to)}`);

export const fetchPersonRatings = (userId: string, from?: string, to?: string) =>
  api<RatingResults>(`/ratings/people/${userId}/${range(from, to)}`);

export const fetchTrainees = () =>
  api<{ trainees: { id: string; name: string; hire_date: string }[] }>("/ratings/trainees/");

export const fetchRatingsOverview = (from?: string, to?: string) =>
  api<{ from: string; to: string; people: OverviewPerson[] }>(`/ratings/overview/${range(from, to)}`);

export const fetchRatingSettings = () => api<RatingSettings>("/ratings/settings/");

export const saveRatingSettings = (body: Omit<RatingSettings, "kinds" | "employees">) =>
  api<RatingSettings>("/ratings/settings/", { method: "PUT", body });
