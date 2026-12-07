import { api } from "./api";

export type ScheduleVisit = {
  visit_id: string;
  date: string;
  week_start: string;
  client_name: string;
  job_title: string;
  visit_status: string;
  headcount: number;
  team: string[];
  estimated_pay: string | null;
  internal?: boolean;
};

export type ScheduleWeek = { week_start: string; visits: number; estimated_pay: string };

export type Schedule = {
  contractor_id: string;
  contractor_name: string;
  from: string;
  to: string;
  visits: ScheduleVisit[];
  weeks: ScheduleWeek[];
};

export type MyScheduleResponse = {
  contractors: { id: string; name: string }[];
  schedule: Schedule | null;
};

export const fetchMySchedule = (contractorId?: string) =>
  api<MyScheduleResponse>(`/my-schedule/${contractorId ? `?contractor=${contractorId}` : ""}`);
