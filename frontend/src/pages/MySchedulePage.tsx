import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useDocumentTitle } from "@/hooks/use-document-title";
import { ApiError, isAdminSession } from "@/lib/api";
import { useSession } from "@/lib/hub-store";
import { fetchMySchedule, type MyScheduleResponse, type ScheduleVisit } from "@/lib/my-schedule";

function fmtDay(iso: string): string {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

function weekLabel(start: string): string {
  const end = new Date(`${start}T12:00:00Z`);
  end.setUTCDate(end.getUTCDate() + 6);
  return `${fmtDay(start)} – ${fmtDay(end.toISOString().slice(0, 10))}`;
}

const money = (v: string | null) => (v == null ? "—" : `$${v}`);

export default function MySchedulePage() {
  const session = useSession();
  const admin = isAdminSession(session);
  useDocumentTitle(admin ? "Contractor Schedules" : "My Schedule");
  const [contractorId, setContractorId] = useState<string | undefined>(undefined);
  const [data, setData] = useState<MyScheduleResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await fetchMySchedule(contractorId));
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not load the schedule");
    } finally {
      setLoading(false);
    }
  }, [contractorId]);

  useEffect(() => {
    load();
  }, [load]);

  const schedule = data?.schedule ?? null;
  const byWeek = useMemo(() => {
    const groups = new Map<string, ScheduleVisit[]>();
    for (const v of schedule?.visits ?? []) {
      groups.set(v.week_start, [...(groups.get(v.week_start) ?? []), v]);
    }
    return groups;
  }, [schedule]);

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold">{admin ? "Contractor Schedules" : "My Schedule"}</h1>
          <p className="text-sm text-muted-foreground max-w-3xl">
            Visits for this week and the next 4 weeks, from Jobber (updated every night). Estimated pay
            uses the visit price and the people on it today. The final amount can change if the price,
            discount or team changes, and tips are added once they come in.
          </p>
        </div>
        {admin && data && (
          <Select value={contractorId ?? ""} onValueChange={setContractorId}>
            <SelectTrigger className="h-9 min-w-[220px]">
              <SelectValue placeholder="Choose a contractor" />
            </SelectTrigger>
            <SelectContent>
              {data.contractors.map((c) => (
                <SelectItem key={c.id} value={c.id}>
                  {c.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>

      {loading && !data ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : !schedule ? (
        <p className="text-sm text-muted-foreground">
          {admin ? "Choose a contractor to see their schedule as they see it." : "No schedule available."}
        </p>
      ) : schedule.visits.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No visits scheduled between {fmtDay(schedule.from)} and {fmtDay(schedule.to)}.
        </p>
      ) : (
        schedule.weeks.map((w) => (
          <section key={w.week_start} className="space-y-2">
            <div className="flex items-baseline justify-between gap-3 flex-wrap">
              <h2 className="font-semibold">Week of {weekLabel(w.week_start)}</h2>
              <span className="text-sm text-muted-foreground">
                {w.visits} {w.visits === 1 ? "visit" : "visits"} · estimated{" "}
                <strong className="text-foreground">${w.estimated_pay}</strong>
              </span>
            </div>
            <div className="rounded-lg border bg-card divide-y">
              {(byWeek.get(w.week_start) ?? []).map((v) => (
                <div key={v.visit_id} className="flex items-center gap-4 p-3 flex-wrap sm:flex-nowrap">
                  <div className="w-28 shrink-0 text-sm font-medium">{fmtDay(v.date)}</div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium truncate">{v.client_name || "Client"}</div>
                    <div className="text-xs text-muted-foreground truncate">
                      {v.job_title}
                      {v.headcount > 1
                        ? ` · ${v.headcount} people${v.team.length ? ` (${v.team.join(", ")})` : ""}`
                        : ""}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="font-semibold">{money(v.estimated_pay)}</div>
                    <div className="text-xs text-muted-foreground">
                      {v.estimated_pay != null ? "estimated" : v.internal ? "No set price" : "Not priced yet"}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>
        ))
      )}
    </div>
  );
}
