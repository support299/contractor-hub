import { useEffect, useMemo, useState } from "react";
import { format } from "date-fns";
import { useSearchParams } from "react-router-dom";
import {
  DollarSign,
  Award,
  Star,
  ThumbsUp,
  ClipboardCheck,
  Crown,
  CalendarIcon,
  CalendarCheck,
  MessageSquare,
  Lock,
  Percent,
  Phone,
  TriangleAlert,
} from "lucide-react";
import type { DateRange } from "react-day-picker";
import { useUsers, useSession } from "@/lib/hub-store";
import { isAdminSession } from "@/lib/api";
import { fetchContractorEarnings, type ContractorEarnings } from "@/lib/contractor-pay";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import {
  fetchForms,
  fetchSubmissions,
  getFileSignedUrl,
  type HubForm,
  type FormSubmission,
} from "@/lib/forms-store";
import {
  fetchGoogleReviewSummary,
  fetchLockInBonuses,
  fetchVisitSummary,
  isConfirmedLockIn,
  isPendingLockIn,
  lockInEventAt,
  pendingLockInEventAt,
  uniqueLockInsByClient,
  rangeToVisitQuery,
  type LockInBonusRow,
  type VisitSummary,
} from "@/lib/lock-in-store";
import {
  PAYROLL_SLUG,
  BONUS_SLUG,
  REVIEW_SLUGS,
  EFFICIENCY_SLUG,
  ABSENCE_SLUG,
  avgStarRating,
  collectFeedback,
  computeBonuses,
  computeEarnings,
  computeEfficiencyScore,
  computeAttendanceScore,
  countAttendance,
  collectIncidents,
  countFeedbackByAudience,
  dateInRange,
  formatMoney,
  initialsOf,
  isIncidentForm,
  isTipForm,
  summarizeTipsForStaff,
  type IncidentFile,
  type IncidentItem,
} from "@/lib/dashboard-metrics";

import { useDocumentTitle } from "@/hooks/use-document-title";

export default function DashboardPage() {
  useDocumentTitle("Dashboard");
  const users = useUsers();
  const session = useSession();
  const admin = isAdminSession(session);
  const [searchParams] = useSearchParams();
  const activeUsers = useMemo(
    () => users.filter((u) => u.status === "active"),
    [users],
  );
  const [selectedId, setSelectedId] = useState<string>("");

  useEffect(() => {
    if (!admin && session?.userId) {
      setSelectedId(session.userId);
      return;
    }
    const fromLink = searchParams.get("user");
    if (admin && fromLink) {
      setSelectedId(fromLink);
    }
  }, [admin, session?.userId, searchParams]);

  const selected = admin
    ? activeUsers.find((u) => u.id === selectedId) ?? activeUsers[0]
    : activeUsers.find((u) => u.id === session?.userId) ??
      activeUsers.find((u) => u.id === selectedId) ??
      activeUsers[0];
  const selectedName = selected?.name ?? session?.name ?? "";
  const firstName = selectedName.split(/\s+/)[0] ?? "there";

  // Default date range: current month
  const now = new Date();
  const [range, setRange] = useState<DateRange | undefined>({
    from: new Date(now.getFullYear(), now.getMonth(), 1),
    to: new Date(now.getFullYear(), now.getMonth() + 1, 0),
  });

  const [payrollForm, setPayrollForm] = useState<HubForm | null>(null);
  const [payrollSubs, setPayrollSubs] = useState<FormSubmission[]>([]);
  const [bonusForm, setBonusForm] = useState<HubForm | null>(null);
  const [bonusSubs, setBonusSubs] = useState<FormSubmission[]>([]);
  const [reviewData, setReviewData] = useState<{ form: HubForm; subs: FormSubmission[] }[]>([]);
  const [efficiencyForm, setEfficiencyForm] = useState<HubForm | null>(null);
  const [efficiencySubs, setEfficiencySubs] = useState<FormSubmission[]>([]);
  const [absenceForm, setAbsenceForm] = useState<HubForm | null>(null);
  const [absenceSubs, setAbsenceSubs] = useState<FormSubmission[]>([]);
  const [incidentData, setIncidentData] = useState<{ form: HubForm; subs: FormSubmission[] }[]>([]);
  const [tipData, setTipData] = useState<{ form: HubForm; subs: FormSubmission[] }[]>([]);
  const [lockIns, setLockIns] = useState<LockInBonusRow[]>([]);
  const [visitSummary, setVisitSummary] = useState<VisitSummary>({ total: 0, byTechnician: {} });
  const [googleFiveStarCount, setGoogleFiveStarCount] = useState(0);

  useEffect(() => {
    let active = true;
    (async () => {
      const forms = await fetchForms();
      const f = forms.find((x) => x.slug === PAYROLL_SLUG) ?? null;
      const b = forms.find((x) => x.slug === BONUS_SLUG) ?? null;
      const e = forms.find((x) => x.slug === EFFICIENCY_SLUG) ?? null;
      const absence = forms.find((x) => x.slug === ABSENCE_SLUG) ?? null;
      const reviewForms = forms.filter((x) => REVIEW_SLUGS.includes(x.slug));
      const incidentForms = forms.filter((x) => isIncidentForm(x));
      const tipForms = forms.filter(isTipForm);
      if (!active) return;
      setPayrollForm(f);
      setBonusForm(b);
      setEfficiencyForm(e);
      setAbsenceForm(absence);
      const [subs, bsubs, rsubs, esubs, asubs, bonuses, isubs, tsubs] = await Promise.all([
        f ? fetchSubmissions(f.id) : Promise.resolve([]),
        b ? fetchSubmissions(b.id) : Promise.resolve([]),
        Promise.all(reviewForms.map((rf) => fetchSubmissions(rf.id))),
        e ? fetchSubmissions(e.id) : Promise.resolve([]),
        absence ? fetchSubmissions(absence.id).catch(() => []) : Promise.resolve([]),
        fetchLockInBonuses().catch(() => [] as LockInBonusRow[]),
        Promise.all(incidentForms.map((form) => fetchSubmissions(form.id).catch(() => []))),
        Promise.all(tipForms.map((form) => fetchSubmissions(form.id).catch(() => []))),
      ]);
      if (!active) return;
      setPayrollSubs(subs);
      setBonusSubs(bsubs);
      setReviewData(reviewForms.map((form, i) => ({ form, subs: rsubs[i] ?? [] })));
      setEfficiencySubs(esubs);
      setAbsenceSubs(asubs);
      setLockIns(bonuses);
      setIncidentData(incidentForms.map((form, i) => ({ form, subs: isubs[i] ?? [] })));
      setTipData(tipForms.map((form, i) => ({ form, subs: tsubs[i] ?? [] })));
    })();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      const summary = await fetchVisitSummary(rangeToVisitQuery(range)).catch(
        () => ({ total: 0, byTechnician: {} }) as VisitSummary,
      );
      if (!active) return;
      setVisitSummary(summary);
    })();
    return () => {
      active = false;
    };
  }, [range]);

  useEffect(() => {
    if (!selected?.id) {
      setGoogleFiveStarCount(0);
      return;
    }
    let active = true;
    fetchGoogleReviewSummary({
      ...rangeToVisitQuery(range),
      technician: selected.id,
    })
      .then((data) => {
        if (active) setGoogleFiveStarCount(data.fiveStar);
      })
      .catch(() => {
        if (active) setGoogleFiveStarCount(0);
      });
    return () => {
      active = false;
    };
  }, [selected?.id, range]);

  // Contractors are paid in Contractor Pay (their % per visit), not through payroll records.
  const NO_EARNINGS: ContractorEarnings = { earnings: {}, tips: {} };
  const [contractorPay, setContractorPay] = useState<ContractorEarnings>(NO_EARNINGS);
  useEffect(() => {
    let active = true;
    const from = range?.from ? format(range.from, "yyyy-MM-dd") : undefined;
    const toDate = range?.to ?? range?.from;
    const to = toDate ? format(toDate, "yyyy-MM-dd") : undefined;
    fetchContractorEarnings(from, to)
      .then((data) => {
        if (active) setContractorPay(data);
      })
      .catch(() => {
        if (active) setContractorPay(NO_EARNINGS);
      });
    return () => {
      active = false;
    };
  }, [range]);

  const earningsOf = (u: (typeof activeUsers)[number] | undefined) =>
    u?.role === "contractor"
      ? contractorPay.earnings[u.id] ?? 0
      : computeEarnings(u, payrollSubs, payrollForm, range);

  const totalEarnings = useMemo(
    () => earningsOf(selected),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [selected, payrollSubs, payrollForm, range, contractorPay],
  );
  const totalEarningsLabel = formatMoney(totalEarnings);

  const totalBonuses = useMemo(
    () => computeBonuses(selected, bonusSubs, bonusForm, range),
    [selected, bonusSubs, bonusForm, range],
  );
  const totalBonusesLabel = formatMoney(totalBonuses);

  const tips = useMemo(
    () => summarizeTipsForStaff(new Set(selected ? [selected.name] : []), tipData, range),
    [selected, tipData, range],
  );

  const visitCount = selected ? (visitSummary.byTechnician[selected.id] ?? 0) : 0;

  const ratingStats = useMemo(
    () => avgStarRating(selected, reviewData, range),
    [selected, reviewData, range],
  );
  const avgRatingLabel = ratingStats.count
    ? `${ratingStats.avg.toFixed(1)}/5.0`
    : "—";
  const ratingSub = ratingStats.count
    ? `Based on ${ratingStats.count} rating${ratingStats.count === 1 ? "" : "s"}`
    : "No ratings yet";

  const feedback = useMemo(
    () => collectFeedback(selected, reviewData, range),
    [selected, reviewData, range],
  );
  const fiveStarCount = googleFiveStarCount;
  const feedbackAudience = useMemo(() => countFeedbackByAudience(feedback), [feedback]);
  const feedbackSub =
    feedback.length === 0
      ? "New and current clients"
      : `${feedbackAudience.newClients} new · ${feedbackAudience.currentClients} current`;
  const engagement =
    visitCount > 0 ? (feedback.length / visitCount) * 100 : null;

  const efficiency = useMemo(
    () => computeEfficiencyScore(selected, efficiencySubs, efficiencyForm, range),
    [selected, efficiencyForm, efficiencySubs, range],
  );
  const efficiencyLabel = `${efficiency}%`;
  const efficiencyBadge =
    efficiency === 100 ? "Perfect" : efficiency >= 80 ? "Above Avg" : "Needs Work";

  const attendance = useMemo(
    () => computeAttendanceScore(selected, absenceSubs, absenceForm, range),
    [selected, absenceForm, absenceSubs, range],
  );
  const attendanceLabel = `${attendance}%`;
  const attendanceBadge =
    attendance === 100 ? "Perfect" : attendance >= 95 ? "On target" : "Below target";

  const attendanceCounts = useMemo(
    () => countAttendance(selected, absenceSubs, absenceForm, range),
    [selected, absenceForm, absenceSubs, range],
  );
  const absenceTotal = attendanceCounts.absent + attendanceCounts.sick;
  const vacationDays = selected?.availableVacationDays;

  const pendingLockIns = useMemo(() => {
    if (!selected) return [];
    return lockIns
      .filter((row) => isPendingLockIn(row) && row.technician === selected.id)
      .sort((a, b) => pendingLockInEventAt(b).localeCompare(pendingLockInEventAt(a)));
  }, [lockIns, selected]);

  const periodLockIns = useMemo(() => {
    if (!selected) return [];
    return lockIns
      .filter((row) => {
        if (!isConfirmedLockIn(row)) return false;
        if (row.technician !== selected.id) return false;
        return dateInRange(lockInEventAt(row), range);
      })
      .sort((a, b) => lockInEventAt(b).localeCompare(lockInEventAt(a)));
  }, [lockIns, selected, range]);
  const lockInClientCount = uniqueLockInsByClient(periodLockIns).length;
  const pendingLockInClientCount = uniqueLockInsByClient(pendingLockIns).length;
  const lockInAmount = periodLockIns.reduce((a, r) => a + r.amount, 0);

  const incidents = useMemo(
    () => collectIncidents(selected, incidentData, range),
    [selected, incidentData, range],
  );
  const complaints = incidents.filter((item) => item.kind === "complaint");
  const damagedItems = incidents.filter((item) => item.kind === "damaged");

  const shoutout = useMemo(() => {
    return (
      feedback.find((f) => f.rating >= 5 && f.comment.trim()) ??
      feedback.find((f) => f.rating >= 5) ??
      null
    );
  }, [feedback]);

  const leaderboard = useMemo(() => {
    return activeUsers
      .map((u) => {
        const earnings = earningsOf(u);
        const { avg, count } = avgStarRating(u, reviewData, range);
        return { user: u, earnings, rating: avg, ratingCount: count };
      })
      .sort((a, b) => b.earnings - a.earnings);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeUsers, payrollSubs, payrollForm, reviewData, range, contractorPay]);


  const rangeLabel = range?.from
    ? range.to && range.to.getTime() !== range.from.getTime()
      ? `${format(range.from, "LLL d, y")} – ${format(range.to, "LLL d, y")}`
      : format(range.from, "LLL d, y")
    : "Pick a date range";

  return (
    <div className="min-h-full bg-gradient-to-br from-emerald-50/40 via-background to-background p-2">
      <div className="max-w-[1400px] mx-auto space-y-6">
        {/* Greeting */}
        <div className="flex items-start justify-between gap-4 flex-wrap">
          <div>
            <h1 className="text-2xl font-bold">
              Welcome back, {firstName}!
            </h1>
            <p className="text-sm text-muted-foreground mt-1">
              Here's your performance overview for this period.
            </p>
          </div>
          {admin ? (
            <div className="rounded-lg border bg-card px-4 py-2 flex items-center gap-2 shadow-sm">
              <span className="text-sm font-medium">Staff:</span>
              <Select value={selected?.id ?? ""} onValueChange={setSelectedId}>
                <SelectTrigger className="h-8 min-w-[200px] border-0 shadow-none focus:ring-0">
                  <SelectValue placeholder="Select staff" />
                </SelectTrigger>
                <SelectContent>
                  {activeUsers.map((u) => (
                    <SelectItem key={u.id} value={u.id}>
                      {u.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : (
            <div className="rounded-lg border bg-card px-4 py-2 text-sm text-muted-foreground shadow-sm">
              Viewing: <span className="font-medium text-foreground">{selectedName || "you"}</span>
            </div>
          )}
        </div>

        {/* Performance header */}
        <div className="flex items-center justify-between gap-4 flex-wrap">
          <h2 className="text-lg font-semibold">Performance Dashboard</h2>
          <Popover>
            <PopoverTrigger asChild>
              <Button
                variant="outline"
                className={cn(
                  "h-9 justify-start text-left font-normal gap-2",
                  !range?.from && "text-muted-foreground",
                )}
              >
                <CalendarIcon className="h-4 w-4" />
                {rangeLabel}
              </Button>
            </PopoverTrigger>
            <PopoverContent className="w-auto p-0" align="end">
              <Calendar
                mode="range"
                selected={range}
                onSelect={setRange}
                numberOfMonths={2}
                initialFocus
                className={cn("p-3 pointer-events-auto")}
              />
            </PopoverContent>
          </Popover>
        </div>

        {/* Stat cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          <StatCard
            label="Total Earnings"
            value={totalEarningsLabel}
            sub={`For ${rangeLabel}`}
            icon={<DollarSign className="h-4 w-4 text-muted-foreground" />}
          />
          <StatCard
            label="Bonuses Earned"
            value={totalBonusesLabel}
            sub={`For ${rangeLabel}`}
            icon={<Award className="h-4 w-4 text-muted-foreground" />}
          />
          <StatCard
            label="Total Tips"
            value={formatMoney(
              // Contractors' tips are paid through Contractor Pay (already part of their earnings).
              selected?.role === "contractor" ? contractorPay.tips[selected.id] ?? 0 : tips.total,
            )}
            sub={`For ${rangeLabel}`}
            icon={<DollarSign className="h-4 w-4 text-muted-foreground" />}
          />
          <StatCard
            label="Total Visits"
            value={String(visitCount)}
            sub={`For ${rangeLabel}`}
            icon={<CalendarCheck className="h-4 w-4 text-muted-foreground" />}
          />
          <StatCard
            label="5 Star Google Reviews"
            value={String(fiveStarCount)}
            sub="From Google"
            icon={<Star className="h-4 w-4 text-amber-500" />}
          />
          <StatCard
            label="Feedback Received"
            value={String(feedback.length)}
            sub={feedbackSub}
            icon={<MessageSquare className="h-4 w-4 text-muted-foreground" />}
          />
          <StatCard
            label="Client Engagement"
            value={engagement == null ? "—" : `${Math.round(engagement)}%`}
            sub="Feedback ÷ visits"
            icon={<Percent className="h-4 w-4 text-muted-foreground" />}
          />
          <StatCard
            label="Average Rating"
            value={avgRatingLabel}
            sub={ratingSub}
            icon={<Star className="h-4 w-4 text-amber-500" />}
          />
          <StatCard
            label="Lock-ins"
            value={String(lockInClientCount)}
            sub={
              pendingLockInClientCount
                ? `${formatMoney(lockInAmount)} · ${pendingLockInClientCount} pending`
                : periodLockIns.length
                  ? formatMoney(lockInAmount)
                  : "Confirmed in this period"
            }
            icon={<Lock className="h-4 w-4 text-muted-foreground" />}
          />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <IncidentPanel
            title="Complaints"
            hint={`Complaints that include ${admin ? firstName : "you"}.`}
            empty="No complaints in this period."
            icon={<Phone className="h-4 w-4 text-rose-600" />}
            items={complaints}
          />
          <IncidentPanel
            title="Damaged / lost"
            hint={`Damaged, broken, or forgotten items logged for ${admin ? firstName : "you"}.`}
            empty="No damaged or lost items in this period."
            icon={<TriangleAlert className="h-4 w-4 text-amber-600" />}
            items={damagedItems}
          />
        </div>

        {/* Main grid */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Left column */}
          <div className="lg:col-span-2 space-y-6">
            {shoutout ? (
            <div className="rounded-xl border bg-card p-5 shadow-sm relative overflow-hidden">
              <div className="flex items-center gap-2 mb-3">
                <span className="inline-flex items-center rounded-full bg-amber-500 text-white px-2.5 py-0.5 text-[10px] font-bold tracking-wide">
                  REVIEW SHOUTOUT
                </span>
                <span className="text-sm font-semibold">5-Star Highlight</span>
              </div>
              <div className="flex gap-4">
                <div className="h-10 w-10 rounded-full bg-emerald-100 text-emerald-700 flex items-center justify-center font-semibold shrink-0">
                  {initialsOf(shoutout.clientName || "A")}
                </div>
                <div className="flex-1 min-w-0">
                  {shoutout.comment ? (
                    <p className="text-sm italic text-foreground/90 whitespace-pre-wrap">
                      "{shoutout.comment}"
                    </p>
                  ) : (
                    <p className="text-sm text-muted-foreground italic">5-star review, no written comment.</p>
                  )}
                  <div className="mt-4 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-sm font-semibold truncate">{shoutout.clientName || "Anonymous"}</p>
                      <p className="text-xs text-muted-foreground">
                        {[shoutout.area, format(new Date(shoutout.createdAt), "LLL d, y")]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </div>
                    <div className="flex gap-0.5 shrink-0">
                      {Array.from({ length: 5 }).map((_, i) => (
                        <Star
                          key={i}
                          className={`h-4 w-4 ${
                            i < Math.round(shoutout.rating)
                              ? "fill-amber-400 text-amber-400"
                              : "text-muted-foreground/30"
                          }`}
                        />
                      ))}
                    </div>
                  </div>
                </div>
              </div>
              <ThumbsUp className="absolute right-6 top-6 h-16 w-16 text-emerald-100 -z-0" />
            </div>
            ) : null}

            {/* Detailed performance metrics */}
            <div className="rounded-xl border bg-card p-5 shadow-sm">
              <div className="flex items-center gap-2 mb-1">
                <ClipboardCheck className="h-4 w-4 text-emerald-600" />
                <h3 className="font-semibold">Detailed Performance Metrics</h3>
              </div>
              <p className="text-xs text-muted-foreground mb-4">
                From Hub form data for this period.
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                <MetricBox label="ATTENDANCE" value={attendanceLabel} badge={attendanceBadge} badgeTone="emerald" />
                <MetricBox label="EFFICIENCY" value={efficiencyLabel} badge={efficiencyBadge} badgeTone="emerald" />
                <MetricBox
                  label="LATE ARRIVALS"
                  value={String(attendanceCounts.late)}
                  badge="This period"
                  badgeTone="emerald"
                />
                <MetricBox
                  label="ABSENCES"
                  value={String(absenceTotal)}
                  badge={attendanceCounts.sick ? `incl. ${attendanceCounts.sick} sick` : "This period"}
                  badgeTone="emerald"
                />
                {/* Contractors don't get vacation days. */}
                {selected?.role !== "contractor" && (
                  <MetricBox
                    label="VACATION DAYS LEFT"
                    value={vacationDays == null ? "—" : String(vacationDays)}
                    badge="Available now"
                    badgeTone="emerald"
                  />
                )}
              </div>
            </div>

            {/* Recent Client Feedback */}
            <div className="rounded-xl border bg-card p-5 shadow-sm">
              <h3 className="font-semibold mb-1">Recent Client Feedback</h3>
              <p className="text-xs text-muted-foreground mb-4">
                New and current client feedback for your work.
              </p>
              {feedback.length === 0 ? (
                <p className="text-sm text-muted-foreground italic">
                  No feedback submitted for {selectedName || "this staff member"} in the selected range.
                </p>
              ) : (
                <div className="space-y-3">
                  {feedback.map((fb) => {
                    const rounded = Math.round(fb.rating);
                    return (
                      <div key={fb.id} className="rounded-lg border p-4">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-sm font-semibold truncate">
                              {fb.clientName || "Anonymous"}
                              {fb.area && (
                                <span className="text-muted-foreground font-normal"> — {fb.area}</span>
                              )}
                            </p>
                            <div className="flex items-center gap-2 mt-1">
                              <div className="flex gap-0.5">
                                {Array.from({ length: 5 }).map((_, i) => (
                                  <Star
                                    key={i}
                                    className={`h-3.5 w-3.5 ${
                                      i < rounded
                                        ? "fill-amber-400 text-amber-400"
                                        : "text-muted-foreground/30"
                                    }`}
                                  />
                                ))}
                              </div>
                              {fb.rating > 0 && (
                                <span className="text-xs text-muted-foreground">
                                  {fb.rating.toFixed(1)}
                                </span>
                              )}
                            </div>
                            <p className="text-[10px] text-muted-foreground mt-1">{fb.formName}</p>
                          </div>
                          <span className="text-xs text-muted-foreground whitespace-nowrap">
                            {format(new Date(fb.createdAt), "LLL d, y")}
                          </span>
                        </div>
                        {fb.comment && (
                          <p className="text-sm mt-3 text-foreground/80 whitespace-pre-wrap">
                            {fb.comment}
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Right column */}
          <div className="space-y-6">
            <div className="rounded-xl border bg-card p-5 shadow-sm">
              <div className="flex items-center gap-2 mb-1">
                <Lock className="h-4 w-4 text-amber-600" />
                <h3 className="font-semibold">Pending lock-ins</h3>
              </div>
              <p className="text-xs text-muted-foreground mb-3">
                In process — moves to confirmed after the first recurring visit.
              </p>
              {pendingLockIns.length === 0 ? (
                <p className="text-sm text-muted-foreground italic">No pending lock-ins.</p>
              ) : (
                <ul className="space-y-2">
                  {pendingLockIns.map((row) => {
                    const when = pendingLockInEventAt(row);
                    const meta = [
                      row.frequency,
                      when ? format(new Date(when), "LLL d, y") : "",
                    ]
                      .filter(Boolean)
                      .join(" · ");
                    return (
                      <li key={row.id} className="flex items-start justify-between gap-2 text-sm">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 min-w-0">
                            <p className="font-medium truncate">{row.clientName || "Client"}</p>
                            <span className="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold bg-amber-100 text-amber-800">
                              Pending
                            </span>
                          </div>
                          {meta ? (
                            <p className="text-xs text-muted-foreground">{meta}</p>
                          ) : null}
                        </div>
                        <span className="font-semibold whitespace-nowrap">
                          {formatMoney(row.amount)}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            <div className="rounded-xl border bg-card p-5 shadow-sm">
              <div className="flex items-center gap-2 mb-1">
                <Lock className="h-4 w-4 text-emerald-600" />
                <h3 className="font-semibold">Confirmed lock-ins</h3>
              </div>
              <p className="text-xs text-muted-foreground mb-3">
                Hub lock-in bonuses for this person in the selected range.
              </p>
              {periodLockIns.length === 0 ? (
                <p className="text-sm text-muted-foreground italic">No confirmed lock-ins.</p>
              ) : (
                <ul className="space-y-2">
                  {periodLockIns.map((row) => {
                    const when = lockInEventAt(row);
                    const meta = [
                      row.frequency,
                      when ? format(new Date(when), "LLL d, y") : "",
                    ]
                      .filter(Boolean)
                      .join(" · ");
                    return (
                      <li key={row.id} className="flex items-start justify-between gap-2 text-sm">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 min-w-0">
                            <p className="font-medium truncate">{row.clientName || "Client"}</p>
                            <span className="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold bg-emerald-100 text-emerald-800">
                              Confirmed
                            </span>
                          </div>
                          {meta ? (
                            <p className="text-xs text-muted-foreground">{meta}</p>
                          ) : null}
                        </div>
                        <span className="font-semibold whitespace-nowrap">
                          {formatMoney(row.amount)}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Leaderboard (admin only — other people's pay should not be visible to staff) */}
            {admin ? (
            <div className="rounded-xl border bg-card p-5 shadow-sm">
              <div className="flex items-center gap-2 mb-1">
                <Crown className="h-4 w-4 text-amber-500" />
                <h3 className="font-semibold">Leaderboard</h3>
              </div>
              <p className="text-xs text-muted-foreground mb-4">
                Top earners for {rangeLabel}.
              </p>
              <div className="space-y-2">
                {leaderboard.length === 0 ? (
                  <p className="text-sm text-muted-foreground italic">No users yet.</p>
                ) : (
                  leaderboard.map((entry, idx) => {
                    const rank = idx + 1;
                    const tone =
                      rank === 1 ? "gold" : rank === 2 ? "silver" : rank === 3 ? "bronze" : undefined;
                    return (
                      <LeaderRow
                        key={entry.user.id}
                        rank={rank}
                        initials={initialsOf(entry.user.name)}
                        name={entry.user.id === selected?.id ? `${entry.user.name} (You)` : entry.user.name}
                        rating={entry.rating}
                        ratingCount={entry.ratingCount}
                        earnings={entry.earnings}
                        tone={tone}
                        highlight={entry.user.id === selected?.id}
                      />
                    );
                  })
                )}
              </div>
            </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}


function IncidentPanel({
  title,
  hint,
  empty,
  icon,
  items,
}: {
  title: string;
  hint: string;
  empty: string;
  icon: React.ReactNode;
  items: IncidentItem[];
}) {
  return (
    <div className="rounded-xl border bg-card p-5 shadow-sm">
      <div className="flex items-center justify-between gap-2 mb-1">
        <div className="flex items-center gap-2 min-w-0">
          {icon}
          <h3 className="font-semibold truncate">{title}</h3>
        </div>
        <span className="text-sm font-bold tabular-nums">{items.length}</span>
      </div>
      <p className="text-xs text-muted-foreground mb-3">{hint}</p>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground italic">{empty}</p>
      ) : (
        <ul className="space-y-3">
          {items.map((item) => (
            <IncidentRow key={item.id} item={item} />
          ))}
        </ul>
      )}
    </div>
  );
}

function formatIncidentWhen(iso: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso.trim());
  if (!match) return "";
  if (!iso.includes("T")) {
    return format(new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])), "LLL d, y");
  }
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? "" : format(parsed, "LLL d, y");
}

const IMAGE_EXT = /\.(jpe?g|png|gif|webp|heic|heif|bmp)$/i;

function isImageFile(file: IncidentFile): boolean {
  return (file.type ?? "").startsWith("image/") || IMAGE_EXT.test(file.name) || IMAGE_EXT.test(file.path);
}

/** Attached photos as thumbnails (tap to open full size); other files as links. */
function IncidentFiles({ files }: { files: IncidentFile[] }) {
  const [urls, setUrls] = useState<Record<string, string | null>>({});
  // Photos the browser can't show (e.g. iPhone HEIC) or that are missing: show a link instead.
  const [broken, setBroken] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let cancelled = false;
    Promise.all(files.map(async (f) => [f.path, await getFileSignedUrl(f.path)] as const)).then((pairs) => {
      if (!cancelled) setUrls(Object.fromEntries(pairs));
    });
    return () => {
      cancelled = true;
    };
  }, [files]);

  if (files.length === 0) return null;
  return (
    <div className="mt-3">
      <p className="text-xs text-muted-foreground mb-1.5">
        {files.length === 1 ? "1 attachment" : `${files.length} attachments`}
      </p>
      <div className="flex flex-wrap gap-2">
        {files.map((f) => {
          const url = urls[f.path];
          if (url === undefined) {
            return <div key={f.path} className="h-20 w-20 rounded-md border bg-muted animate-pulse" />;
          }
          if (!url) {
            return (
              <span key={f.path} className="text-xs text-muted-foreground">
                {f.name} (not available)
              </span>
            );
          }
          return isImageFile(f) && !broken[f.path] ? (
            <a key={f.path} href={url} target="_blank" rel="noopener noreferrer" title={f.name}>
              <img
                src={url}
                alt={f.name}
                loading="lazy"
                onError={() => setBroken((b) => ({ ...b, [f.path]: true }))}
                className="h-20 w-20 rounded-md border object-cover hover:opacity-90"
              />
            </a>
          ) : (
            <a
              key={f.path}
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs text-emerald-700 hover:underline break-all"
            >
              {f.name}
            </a>
          );
        })}
      </div>
    </div>
  );
}

function IncidentRow({ item }: { item: IncidentItem }) {
  const whenLabel = item.when ? formatIncidentWhen(item.when) : "";
  return (
    <li className="rounded-lg border p-3">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm font-semibold truncate">{item.title}</p>
        {whenLabel ? (
          <span className="text-xs text-muted-foreground whitespace-nowrap">{whenLabel}</span>
        ) : null}
      </div>
      {item.details.length > 0 ? (
        <dl className="mt-2 space-y-1">
          {item.details.map((detail) => (
            <div key={detail.label} className="text-xs">
              <dt className="text-muted-foreground inline">{detail.label}: </dt>
              <dd className="inline text-foreground/90 whitespace-pre-wrap">{detail.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <IncidentFiles files={item.files} />
    </li>
  );
}

function StatCard({
  label,
  value,
  sub,
  icon,
}: {
  label: string;
  value: string;
  sub: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border bg-card p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">{label}</p>
        {icon}
      </div>
      <p className="text-2xl font-bold mt-2">{value}</p>
      <p className="text-xs text-emerald-600 mt-2 flex items-center gap-1">{sub}</p>
    </div>
  );
}

function MetricBox({
  label,
  value,
  badge,
  badgeTone,
}: {
  label: string;
  value: string;
  badge: string;
  badgeTone: "emerald";
}) {
  const toneClasses = {
    emerald: "bg-emerald-100 text-emerald-700",
  }[badgeTone];
  return (
    <div className="rounded-lg border p-3 text-center">
      <p className="text-[10px] font-semibold tracking-wider text-muted-foreground">{label}</p>
      <p className="text-2xl font-bold mt-1">{value}</p>
      <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-medium mt-2 ${toneClasses}`}>
        {badge}
      </span>
    </div>
  );
}

function LeaderRow({
  rank,
  initials,
  name,
  rating,
  ratingCount,
  earnings,
  tone,
  highlight,
}: {
  rank: number;
  initials: string;
  name: string;
  rating: number;
  ratingCount: number;
  earnings: number;
  tone?: "gold" | "silver" | "bronze";
  highlight?: boolean;
}) {
  const rankTone =
    tone === "gold"
      ? "bg-amber-500 text-white"
      : tone === "silver"
      ? "bg-gray-300 text-gray-800"
      : tone === "bronze"
      ? "bg-amber-700 text-white"
      : "bg-muted text-muted-foreground";
  return (
    <div
      className={`flex items-center gap-3 p-2.5 rounded-lg ${
        highlight ? "bg-emerald-50 border-l-4 border-emerald-500" : ""
      }`}
    >
      <div className={`h-6 w-6 rounded-full flex items-center justify-center text-xs font-bold ${rankTone}`}>
        {rank}
      </div>
      <div className="h-8 w-8 rounded-full bg-muted flex items-center justify-center text-xs font-semibold">
        {initials}
      </div>
      <div className="flex-1 min-w-0">
        <p className={`text-sm font-semibold truncate ${highlight ? "text-emerald-700" : ""}`}>{name}</p>
        <p className="text-xs text-muted-foreground flex items-center gap-1">
          <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
          {ratingCount > 0 ? `${rating.toFixed(1)} (${ratingCount})` : "No ratings"}
        </p>
      </div>
      <div className="text-right">
        <p className="text-sm font-bold">{formatMoney(earnings)}</p>
        <p className="text-[10px] text-muted-foreground">earnings</p>
      </div>
    </div>
  );
}
