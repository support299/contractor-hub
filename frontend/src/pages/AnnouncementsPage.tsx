import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { format } from "date-fns";
import { Megaphone, Search, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useConfirm } from "@/components/confirm-dialog";
import { useDocumentTitle } from "@/hooks/use-document-title";
import { ApiError } from "@/lib/api";
import {
  fetchAnnouncement,
  fetchAnnouncementOptions,
  fetchAnnouncements,
  previewAnnouncement,
  retryAnnouncement,
  sendAnnouncement,
  type AnnouncementDetail,
  type AnnouncementList,
  type AnnouncementOptions,
  type AnnouncementPreview,
  type AnnouncementRecipient,
  type AnnouncementSummary,
  type Audience,
  type ReceivedAnnouncement,
  type Tally,
} from "@/lib/announcements";
import { cn } from "@/lib/utils";

const TITLE_MAX = 150;
const MESSAGE_MAX = 2000;
const EMPTY_AUDIENCE: Audience = { roles: [], areas: [], positions: [], user_ids: [] };

const errText = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);
const when = (iso: string) => format(new Date(iso), "MMM d, yyyy 'at' h:mm a");

function toggle(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

function Chip({ on, children, onClick }: { on: boolean; children: React.ReactNode; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={on}
      className={cn(
        "rounded-full border px-3 py-1 text-sm transition-colors",
        on ? "border-emerald-600 bg-emerald-600 text-white" : "bg-background hover:bg-muted",
      )}
    >
      {children}
    </button>
  );
}

function audienceText(a: Audience, names: Map<string, string>): string {
  const parts: string[] = [];
  if (a.roles?.length) {
    const who = a.roles.map((r) => (r === "employee" ? "employees" : "contractors")).join(" and ");
    const filters = [
      a.positions?.length ? a.positions.join(", ") : "",
      a.areas?.length ? `in ${a.areas.join(", ")}` : "",
    ].filter(Boolean);
    parts.push(filters.length ? `${who}: ${filters.join(" ")}` : `all ${who}`);
  }
  if (a.user_ids?.length) {
    const picked = a.user_ids.map((id) => names.get(id)).filter(Boolean);
    parts.push(picked.length ? picked.join(", ") : `${a.user_ids.length} people`);
  }
  return parts.join(" + ") || "—";
}

function tallyText(label: string, t: Tally, missingLabel: string): string {
  const bits = [`${t.sent} ${label}`];
  if (t.failed) bits.push(`${t.failed} failed`);
  if (t.missing) bits.push(`${t.missing} ${missingLabel}`);
  if (t.pending) bits.push(`${t.pending} sending`);
  return bits.join(" · ");
}

const STATUS: Record<AnnouncementRecipient["email_status"], { text: string; cls: string }> = {
  "": { text: "—", cls: "text-muted-foreground" },
  pending: { text: "Sending…", cls: "text-muted-foreground" },
  sent: { text: "Sent", cls: "text-emerald-700" },
  failed: { text: "Failed", cls: "text-red-600 font-medium" },
  missing: { text: "No address", cls: "text-amber-700" },
};

export default function AnnouncementsPage() {
  useDocumentTitle("Announcements");
  const [list, setList] = useState<AnnouncementList | null>(null);
  const [tab, setTab] = useState("new");
  const [searchParams, setSearchParams] = useSearchParams();
  const openId = searchParams.get("id");

  const load = useCallback(async () => {
    try {
      setList(await fetchAnnouncements());
    } catch (e) {
      toast.error(errText(e, "Couldn't load announcements."));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const open = (id: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (id) next.set("id", id);
    else next.delete("id");
    setSearchParams(next, { replace: true });
  };

  if (!list) return <p className="text-sm text-muted-foreground p-4">Loading…</p>;

  return (
    <div className="max-w-5xl mx-auto space-y-4 p-2">
      <div className="flex items-center gap-2">
        <Megaphone className="h-5 w-5 text-emerald-700" />
        <h1 className="text-2xl font-bold">Announcements</h1>
      </div>
      {list.can_send ? (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="new">New announcement</TabsTrigger>
            <TabsTrigger value="history">History ({list.items.length})</TabsTrigger>
          </TabsList>
          {/* Kept mounted so a half-written draft survives a look at History. */}
          <TabsContent value="new" forceMount className="mt-4 data-[state=inactive]:hidden">
            <Composer
              onSent={(id) => {
                void load();
                setTab("history");
                open(id);
              }}
            />
          </TabsContent>
          <TabsContent value="history" className="mt-4">
            <History items={list.items} onOpen={open} />
          </TabsContent>
        </Tabs>
      ) : (
        <Received items={list.items} onOpen={open} />
      )}
      {openId ? (
        <DetailDialog id={openId} canSend={list.can_send} onClose={() => open(null)} onChanged={load} />
      ) : null}
    </div>
  );
}

function Composer({ onSent }: { onSent: (id: string) => void }) {
  const [opts, setOpts] = useState<AnnouncementOptions | null>(null);
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [sendEmail, setSendEmail] = useState(true);
  const [sendSms, setSendSms] = useState(false);
  const [audience, setAudience] = useState<Audience>(EMPTY_AUDIENCE);
  const [search, setSearch] = useState("");
  const [preview, setPreview] = useState<AnnouncementPreview | null>(null);
  const [showNames, setShowNames] = useState(false);
  const [sending, setSending] = useState(false);
  const [ask, confirmDialog] = useConfirm();

  useEffect(() => {
    fetchAnnouncementOptions()
      .then(setOpts)
      .catch((e) => toast.error(errText(e, "Couldn't load staff.")));
  }, []);

  useEffect(() => {
    let stale = false;
    const t = window.setTimeout(() => {
      previewAnnouncement(audience)
        .then((p) => !stale && setPreview(p))
        .catch(() => !stale && setPreview(null));
    }, 250);
    return () => {
      stale = true;
      window.clearTimeout(t);
    };
  }, [audience]);

  const names = useMemo(() => new Map((opts?.people ?? []).map((p) => [p.id, p.name])), [opts]);
  const matches = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q || !opts) return [];
    return opts.people.filter((p) => p.name.toLowerCase().includes(q)).slice(0, 8);
  }, [opts, search]);

  const set = (patch: Partial<Audience>) => setAudience((a) => ({ ...a, ...patch }));
  const count = preview?.count ?? 0;
  const canSend = !sending && title.trim() && message.trim() && count > 0;

  const submit = async () => {
    const channels = [sendEmail && "email", sendSms && "text", "a Hub notification"].filter(Boolean).join(", ");
    const ok = await ask({
      title: `Send to ${count} ${count === 1 ? "person" : "people"}?`,
      body: (
        <div className="space-y-2 text-sm">
          <p>
            <strong>{title.trim()}</strong> goes out right away by {channels}.
          </p>
          {sendEmail && preview?.no_email ? <p>{preview.no_email} have no email address and won't get the email.</p> : null}
          {sendSms && preview?.no_phone ? <p>{preview.no_phone} have no phone number and won't get the text.</p> : null}
          <p>This can't be undone.</p>
        </div>
      ),
      confirmLabel: "Send now",
    });
    if (!ok) return;
    setSending(true);
    try {
      const ann = await sendAnnouncement({
        title: title.trim(),
        message: message.trim(),
        send_email: sendEmail,
        send_sms: sendSms,
        audience,
      });
      toast.success("Announcement is sending.");
      setTitle("");
      setMessage("");
      setAudience(EMPTY_AUDIENCE);
      onSent(ann.id);
    } catch (e) {
      toast.error(errText(e, "Couldn't send the announcement."));
    } finally {
      setSending(false);
    }
  };

  if (!opts) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const groupsOn = audience.roles.length > 0;

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <div className="space-y-5 rounded-xl border bg-card p-5 shadow-sm">
        <div className="space-y-2">
          <Label htmlFor="ann-title">Title</Label>
          <Input
            id="ann-title"
            value={title}
            maxLength={TITLE_MAX}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Holiday schedule"
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="ann-message">Message</Label>
          <Textarea
            id="ann-message"
            value={message}
            maxLength={MESSAGE_MAX}
            rows={7}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Write your announcement…"
          />
          <p className="text-xs text-muted-foreground text-right">
            {message.length}/{MESSAGE_MAX}
            {sendSms && message.length > 300 ? " · long texts are split into several messages" : ""}
          </p>
        </div>

        <div className="space-y-2">
          <Label>Send by</Label>
          <div className="flex flex-wrap gap-5">
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={sendEmail} onCheckedChange={(v) => setSendEmail(v === true)} />
              Email <span className="text-muted-foreground">(from {opts.email_from})</span>
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox checked={sendSms} onCheckedChange={(v) => setSendSms(v === true)} />
              Text
            </label>
          </div>
          <p className="text-xs text-muted-foreground">Everyone also gets it as a notification in the Hub (the bell).</p>
        </div>

        <div className="space-y-3">
          <Label>Send to</Label>
          <div className="flex flex-wrap gap-2">
            <Chip on={audience.roles.includes("employee")} onClick={() => set({ roles: toggle(audience.roles, "employee") })}>
              Employees
            </Chip>
            <Chip on={audience.roles.includes("contractor")} onClick={() => set({ roles: toggle(audience.roles, "contractor") })}>
              Contractors
            </Chip>
          </div>
          {groupsOn ? (
            <div className="space-y-3 rounded-lg bg-muted/40 p-3">
              <p className="text-xs text-muted-foreground">
                Optional: narrow it down. Pick nothing to include everyone in the groups above.
              </p>
              {opts.areas.length ? (
                <div className="space-y-1.5">
                  <p className="text-sm font-medium">Areas</p>
                  <div className="flex flex-wrap gap-2">
                    {opts.areas.map((a) => (
                      <Chip key={a} on={audience.areas.includes(a)} onClick={() => set({ areas: toggle(audience.areas, a) })}>
                        {a}
                      </Chip>
                    ))}
                  </div>
                </div>
              ) : null}
              {opts.positions.length ? (
                <div className="space-y-1.5">
                  <p className="text-sm font-medium">Positions</p>
                  <div className="flex flex-wrap gap-2">
                    {opts.positions.map((p) => (
                      <Chip
                        key={p}
                        on={audience.positions.includes(p)}
                        onClick={() => set({ positions: toggle(audience.positions, p) })}
                      >
                        {p}
                      </Chip>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="space-y-2">
            <p className="text-sm font-medium">Add specific people</p>
            <div className="relative">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                className="pl-9"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by name"
              />
            </div>
            {matches.length ? (
              <div className="rounded-lg border divide-y">
                {matches.map((p) => (
                  <label key={p.id} className="flex items-center gap-2 px-3 py-2 text-sm cursor-pointer hover:bg-muted/50">
                    <Checkbox
                      checked={audience.user_ids.includes(p.id)}
                      onCheckedChange={() => set({ user_ids: toggle(audience.user_ids, p.id) })}
                    />
                    <span className="flex-1">{p.name}</span>
                    <span className="text-xs text-muted-foreground">{p.position || p.role}</span>
                  </label>
                ))}
              </div>
            ) : null}
            {audience.user_ids.length ? (
              <div className="flex flex-wrap gap-2">
                {audience.user_ids.map((id) => (
                  <span key={id} className="inline-flex items-center gap-1 rounded-full bg-muted px-3 py-1 text-sm">
                    {names.get(id) ?? "Unknown"}
                    <button
                      type="button"
                      aria-label={`Remove ${names.get(id) ?? "person"}`}
                      onClick={() => set({ user_ids: audience.user_ids.filter((x) => x !== id) })}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      </div>

      <div className="space-y-3 rounded-xl border bg-card p-5 shadow-sm h-fit lg:sticky lg:top-4">
        <p className="text-sm text-muted-foreground">Recipients</p>
        <p className="text-3xl font-bold tabular-nums">{count}</p>
        {preview && count > 0 ? (
          <>
            {sendEmail && preview.no_email ? (
              <p className="text-xs text-amber-700">{preview.no_email} without an email address</p>
            ) : null}
            {sendSms && preview.no_phone ? (
              <p className="text-xs text-amber-700">{preview.no_phone} without a phone number</p>
            ) : null}
            <button type="button" className="text-sm text-emerald-700 underline" onClick={() => setShowNames((v) => !v)}>
              {showNames ? "Hide names" : "Show names"}
            </button>
            {showNames ? (
              <ul className="max-h-64 overflow-auto text-sm space-y-0.5">
                {preview.people.map((p) => (
                  <li key={p.id}>{p.name}</li>
                ))}
              </ul>
            ) : null}
          </>
        ) : (
          <p className="text-xs text-muted-foreground">Pick a group or add people.</p>
        )}
        <Button className="w-full" disabled={!canSend} onClick={() => void submit()}>
          {sending ? "Sending…" : "Send announcement"}
        </Button>
      </div>
      {confirmDialog}
    </div>
  );
}

function History({ items, onOpen }: { items: AnnouncementSummary[]; onOpen: (id: string) => void }) {
  if (!items.length) return <p className="text-sm text-muted-foreground italic">No announcements sent yet.</p>;
  return (
    <div className="space-y-2">
      {items.map((a) => (
        <button
          key={a.id}
          type="button"
          onClick={() => onOpen(a.id)}
          className="w-full text-left rounded-xl border bg-card p-4 shadow-sm hover:bg-muted/40"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="font-semibold">{a.title}</p>
            <p className="text-xs text-muted-foreground">
              {when(a.created_at)}
              {a.sent_by ? ` · by ${a.sent_by}` : ""}
            </p>
          </div>
          <p className="text-sm text-muted-foreground line-clamp-1 mt-0.5">{a.message}</p>
          <p className="text-xs mt-2">
            {a.counts.people} {a.counts.people === 1 ? "person" : "people"}
            {a.send_email ? ` · ${tallyText("emailed", a.counts.email, "no email")}` : ""}
            {a.send_sms ? ` · ${tallyText("texted", a.counts.sms, "no phone")}` : ""}
            {a.counts.email.failed || a.counts.sms.failed ? (
              <span className="ml-2 text-red-600 font-medium">Some failed</span>
            ) : null}
          </p>
        </button>
      ))}
    </div>
  );
}

function Received({ items, onOpen }: { items: ReceivedAnnouncement[]; onOpen: (id: string) => void }) {
  if (!items.length) return <p className="text-sm text-muted-foreground italic">No announcements yet.</p>;
  return (
    <div className="space-y-2">
      {items.map((a) => (
        <button
          key={a.id}
          type="button"
          onClick={() => onOpen(a.id)}
          className="w-full text-left rounded-xl border bg-card p-4 shadow-sm hover:bg-muted/40"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="font-semibold">{a.title}</p>
            <p className="text-xs text-muted-foreground">{when(a.created_at)}</p>
          </div>
          <p className="text-sm text-muted-foreground line-clamp-2 mt-0.5 whitespace-pre-line">{a.message}</p>
        </button>
      ))}
    </div>
  );
}

function DetailDialog({
  id,
  canSend,
  onClose,
  onChanged,
}: {
  id: string;
  canSend: boolean;
  onClose: () => void;
  onChanged: () => void;
}) {
  const [data, setData] = useState<AnnouncementDetail | ReceivedAnnouncement | null>(null);
  const [names, setNames] = useState<Map<string, string>>(new Map());
  const [retrying, setRetrying] = useState(false);
  // The parent passes new functions on every render; keep the latest without refetching.
  const closeRef = useRef(onClose);
  const changedRef = useRef(onChanged);
  closeRef.current = onClose;
  changedRef.current = onChanged;

  const load = useCallback(async () => {
    try {
      setData(await fetchAnnouncement(id));
    } catch (e) {
      toast.error(errText(e, "Couldn't open this announcement."));
      closeRef.current();
    }
  }, [id]);

  useEffect(() => {
    setData(null);
    void load();
  }, [load]);

  useEffect(() => {
    if (!canSend) return;
    fetchAnnouncementOptions()
      .then((o) => setNames(new Map(o.people.map((p) => [p.id, p.name]))))
      .catch(() => undefined);
  }, [canSend]);

  const detail = data && "recipients" in data ? data : null;
  // A send cut off by a server restart stops counting as "sending" after a while.
  const sendingNow = detail?.status === "sending" && !detail.stuck;

  // Refresh while it's still going out; update the history once it's done.
  const wasSending = useRef(false);
  useEffect(() => {
    if (!sendingNow) {
      if (wasSending.current) changedRef.current();
      wasSending.current = false;
      return;
    }
    wasSending.current = true;
    const t = window.setTimeout(() => void load(), 2500);
    return () => window.clearTimeout(t);
  }, [sendingNow, data, load]);

  const unsent = detail
    ? detail.recipients.filter((r) => ["failed", "pending"].includes(r.email_status) || ["failed", "pending"].includes(r.sms_status)).length
    : 0;

  const retry = async () => {
    setRetrying(true);
    try {
      const res = await retryAnnouncement(id);
      toast.success(`Resending to ${res.retried} ${res.retried === 1 ? "person" : "people"}.`);
      setData(res);
    } catch (e) {
      toast.error(errText(e, "Couldn't resend."));
    } finally {
      setRetrying(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{data?.title ?? "Announcement"}</DialogTitle>
        </DialogHeader>
        {!data ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          <div className="space-y-4">
            <p className="text-xs text-muted-foreground">
              {when(data.created_at)}
              {data.sent_by ? ` · from ${data.sent_by}` : ""}
            </p>
            <p className="whitespace-pre-line text-sm">{data.message}</p>
            {detail ? (
              <div className="space-y-3 border-t pt-4">
                <p className="text-sm">
                  <span className="text-muted-foreground">Sent to: </span>
                  {audienceText(detail.audience, names)}
                </p>
                <p className="text-sm">
                  <span className="text-muted-foreground">By: </span>
                  {[detail.send_email && "email", detail.send_sms && "text", "Hub notification"].filter(Boolean).join(", ")}
                  {sendingNow ? <span className="ml-2 text-muted-foreground">(still sending…)</span> : null}
                </p>
                <div className="overflow-x-auto rounded-lg border">
                  <table className="w-full text-sm">
                    <thead className="bg-muted/50 text-left">
                      <tr>
                        <th className="px-3 py-2 font-medium">Name</th>
                        {detail.send_email ? <th className="px-3 py-2 font-medium">Email</th> : null}
                        {detail.send_sms ? <th className="px-3 py-2 font-medium">Text</th> : null}
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {detail.recipients.map((r, i) => (
                        <tr key={`${r.name}-${i}`}>
                          <td className="px-3 py-2">{r.name}</td>
                          {detail.send_email ? (
                            <td className={cn("px-3 py-2", STATUS[r.email_status].cls)}>{STATUS[r.email_status].text}</td>
                          ) : null}
                          {detail.send_sms ? (
                            <td className={cn("px-3 py-2", STATUS[r.sms_status].cls)}>{STATUS[r.sms_status].text}</td>
                          ) : null}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {!sendingNow && unsent > 0 ? (
                  <Button variant="outline" disabled={retrying} onClick={() => void retry()}>
                    {retrying ? "Resending…" : `Resend to ${unsent} that didn't go through`}
                  </Button>
                ) : null}
              </div>
            ) : null}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
