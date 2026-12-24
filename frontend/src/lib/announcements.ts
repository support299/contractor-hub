import { api } from "@/lib/api";

export type Audience = {
  roles: string[];
  areas: string[];
  positions: string[];
  user_ids: string[];
};

export type Tally = { sent: number; failed: number; missing: number; pending: number };

export type AnnouncementSummary = {
  id: string;
  title: string;
  message: string;
  send_email: boolean;
  send_sms: boolean;
  audience: Audience;
  sent_by: string;
  created_at: string;
  status: "sending" | "done";
  stuck: boolean;
  counts: { people: number; email: Tally; sms: Tally };
};

export type AnnouncementRecipient = {
  name: string;
  email: string;
  phone: string;
  email_status: "" | "pending" | "sent" | "failed" | "missing";
  sms_status: "" | "pending" | "sent" | "failed" | "missing";
};

export type AnnouncementDetail = AnnouncementSummary & { recipients: AnnouncementRecipient[] };

export type ReceivedAnnouncement = {
  id: string;
  title: string;
  message: string;
  sent_by: string;
  created_at: string;
};

export type AnnouncementPerson = {
  id: string;
  name: string;
  role: string;
  position: string;
  areas: string[];
  has_email: boolean;
  has_phone: boolean;
};

export type AnnouncementOptions = {
  areas: string[];
  positions: string[];
  people: AnnouncementPerson[];
  email_from: string;
};

export type AnnouncementPreview = {
  count: number;
  no_email: number;
  no_phone: number;
  people: { id: string; name: string }[];
};

export type AnnouncementList =
  | { can_send: true; items: AnnouncementSummary[] }
  | { can_send: false; items: ReceivedAnnouncement[] };

export const fetchAnnouncements = () => api<AnnouncementList>("/announcements/");

export const fetchAnnouncement = (id: string) =>
  api<AnnouncementDetail | ReceivedAnnouncement>(`/announcements/${id}/`);

export const fetchAnnouncementOptions = () => api<AnnouncementOptions>("/announcements/options/");

export const previewAnnouncement = (audience: Audience) =>
  api<AnnouncementPreview>("/announcements/preview/", { method: "POST", body: { audience } });

export const sendAnnouncement = (body: {
  title: string;
  message: string;
  send_email: boolean;
  send_sms: boolean;
  audience: Audience;
}) => api<AnnouncementDetail>("/announcements/", { method: "POST", body });

export const retryAnnouncement = (id: string) =>
  api<AnnouncementDetail & { retried: number }>(`/announcements/${id}/retry/`, { method: "POST" });
