import { useCallback, useEffect, useMemo, useState } from "react";
import { Star } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useDocumentTitle } from "@/hooks/use-document-title";
import { ApiError } from "@/lib/api";
import {
  fetchMyRatings,
  fetchPersonRatings,
  fetchRatingSettings,
  fetchRatingsHome,
  fetchRatingsOverview,
  fetchTrainees,
  saveRatingSettings,
  submitRating,
  type OverviewPerson,
  type RatingKind,
  type RatingPeriod,
  type RatingResults,
  type RatingSettings,
  type RatingTodo,
  type RatingsHome,
} from "@/lib/ratings";
import { cn } from "@/lib/utils";

const errMsg = (err: unknown, fallback: string) => (err instanceof ApiError ? err.message : fallback);

const RANGES = [
  { id: "30", label: "Last 30 days" },
  { id: "90", label: "Last 3 months" },
  { id: "365", label: "Last 12 months" },
];

function rangeFrom(days: string): string {
  const d = new Date();
  d.setDate(d.getDate() - Number(days));
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function RangeSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="h-9 w-[170px]">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {RANGES.map((r) => (
          <SelectItem key={r.id} value={r.id}>
            {r.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function Stars({
  value,
  onChange,
  size = "h-6 w-6",
}: {
  value: number;
  onChange?: (n: number) => void;
  size?: string;
}) {
  return (
    <div className="flex gap-0.5">
      {[1, 2, 3, 4, 5].map((n) => {
        const on = n <= Math.round(value);
        const icon = <Star className={size} fill={on ? "currentColor" : "none"} />;
        return onChange ? (
          <button
            type="button"
            key={n}
            onClick={() => onChange(n)}
            className={on ? "text-amber-500" : "text-muted-foreground"}
            aria-label={`${n} star${n > 1 ? "s" : ""}`}
          >
            {icon}
          </button>
        ) : (
          <span key={n} className={on ? "text-amber-500" : "text-muted-foreground/40"}>
            {icon}
          </span>
        );
      })}
    </div>
  );
}

// ---------- Rate ----------

function RateCard({ item, onDone }: { item: RatingTodo; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [scores, setScores] = useState<Record<string, number>>({});
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);
  const complete = item.categories.every((c) => scores[c.id]);

  const send = async () => {
    if (!complete || saving) return;
    setSaving(true);
    try {
      await submitRating({
        ratee_id: item.ratee_id,
        kind: item.kind,
        period: item.period,
        period_start: item.period_start,
        scores,
        comment,
      });
      toast.success(`Thanks! Your rating for ${item.ratee_name} was saved.`);
      onDone();
    } catch (err) {
      toast.error(errMsg(err, "Could not save the rating"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <CardTitle className="text-base">{item.ratee_name}</CardTitle>
            <p className="text-sm text-muted-foreground">
              {item.kind_label} · {item.period_label}
              {item.note ? ` · ${item.note}` : ""}
            </p>
          </div>
          {!open && (
            <Button size="sm" onClick={() => setOpen(true)}>
              Rate
            </Button>
          )}
        </div>
      </CardHeader>
      {open && (
        <CardContent className="space-y-4">
          <div className="space-y-3">
            {item.categories.map((c) => (
              <div key={c.id} className="flex items-center justify-between gap-4 flex-wrap">
                <span className="text-sm font-medium">{c.name}</span>
                <Stars value={scores[c.id] ?? 0} onChange={(n) => setScores((s) => ({ ...s, [c.id]: n }))} />
              </div>
            ))}
          </div>
          <Textarea
            placeholder="Comment (optional)"
            value={comment}
            maxLength={2000}
            onChange={(e) => setComment(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            Your rating is anonymous: {item.ratee_name} sees the averages and comments, not who wrote them.
          </p>
          <div className="flex gap-2 justify-end">
            <Button variant="outline" onClick={() => setOpen(false)} disabled={saving}>
              Cancel
            </Button>
            <Button onClick={send} disabled={!complete || saving}>
              {saving ? "Saving…" : complete ? "Submit rating" : "Rate every line first"}
            </Button>
          </div>
        </CardContent>
      )}
    </Card>
  );
}

function RateTab({ home, reload }: { home: RatingsHome; reload: () => void }) {
  const open = home.todo.filter((i) => !i.done);
  const current = open.filter((i) => i.current);
  const earlier = open.filter((i) => !i.current);
  const done = home.todo.filter((i) => i.done);
  return (
    <div className="space-y-6">
      {open.length === 0 && (
        <p className="text-sm text-muted-foreground">
          Nothing to rate right now. People you work with on visits show up here.
        </p>
      )}
      {current.length > 0 && (
        <div className="space-y-3">
          {current.map((i) => (
            <RateCard key={`${i.ratee_id}-${i.kind}-${i.period}-${i.period_start}`} item={i} onDone={reload} />
          ))}
        </div>
      )}
      {earlier.length > 0 && (
        <div className="space-y-3">
          <h3 className="text-sm font-semibold text-muted-foreground">Still open from the last period</h3>
          {earlier.map((i) => (
            <RateCard key={`${i.ratee_id}-${i.kind}-${i.period}-${i.period_start}`} item={i} onDone={reload} />
          ))}
        </div>
      )}
      {done.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-sm font-semibold text-muted-foreground">Already rated</h3>
          {done.map((i) => (
            <p key={`${i.ratee_id}-${i.kind}-${i.period}-${i.period_start}`} className="text-sm">
              ✓ {i.ratee_name} <span className="text-muted-foreground">· {i.kind_label} · {i.period_label}</span>
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------- Results ----------

function ResultsView({ data, emptyText }: { data: RatingResults; emptyText: string }) {
  const s = data.summary;
  if (s.count === 0) return <p className="text-sm text-muted-foreground">{emptyText}</p>;
  return (
    <div className="space-y-5">
      <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-6">
        <Card>
          <CardContent className="pt-4">
            <p className="text-xs text-muted-foreground">Overall</p>
            <p className="text-2xl font-bold">{s.overall ?? "—"}</p>
            <p className="text-xs text-muted-foreground">
              {s.count} rating{s.count === 1 ? "" : "s"}
            </p>
          </CardContent>
        </Card>
        {s.categories.map((c) => (
          <Card key={c.name}>
            <CardContent className="pt-4 space-y-1">
              <p className="text-xs text-muted-foreground">{c.name}</p>
              <p className="text-xl font-bold">{c.average ?? "—"}</p>
              <Stars value={Number(c.average ?? 0)} size="h-4 w-4" />
            </CardContent>
          </Card>
        ))}
      </div>
      <div className="space-y-2">
        {data.ratings.map((r) => (
          <div key={r.id} className="rounded-lg border p-3 space-y-1">
            <div className="flex justify-between gap-2 flex-wrap text-sm">
              <span className="font-medium">
                {r.period_label} <span className="text-muted-foreground font-normal">· {r.kind_label}</span>
              </span>
              {r.rater_name && <span className="text-muted-foreground">by {r.rater_name}</span>}
            </div>
            <p className="text-sm text-muted-foreground">
              {r.scores.map((sc) => `${sc.name} ${sc.score}/5`).join(" · ")}
            </p>
            {r.comment && <p className="text-sm whitespace-pre-wrap">“{r.comment}”</p>}
          </div>
        ))}
      </div>
    </div>
  );
}

function useResults(load: (from: string) => Promise<RatingResults>, days: string, deps: unknown[]) {
  const [data, setData] = useState<RatingResults | null>(null);
  useEffect(() => {
    let alive = true;
    setData(null);
    load(rangeFrom(days))
      .then((d) => alive && setData(d))
      .catch((err) => toast.error(errMsg(err, "Could not load the ratings")));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days, ...deps]);
  return data;
}

function MyResultsTab() {
  const [days, setDays] = useState("90");
  const data = useResults((from) => fetchMyRatings(from), days, []);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <p className="text-sm text-muted-foreground">How others rated you. Ratings are anonymous.</p>
        <RangeSelect value={days} onChange={setDays} />
      </div>
      {data ? <ResultsView data={data} emptyText="No ratings for you in this period yet." /> : <Loading />}
    </div>
  );
}

function TraineesTab() {
  const [trainees, setTrainees] = useState<{ id: string; name: string; hire_date: string }[] | null>(null);
  const [who, setWho] = useState<string>("");
  const [days, setDays] = useState("90");
  useEffect(() => {
    fetchTrainees()
      .then((r) => setTrainees(r.trainees))
      .catch((err) => toast.error(errMsg(err, "Could not load trainees")));
  }, []);
  if (!trainees) return <Loading />;
  if (trainees.length === 0)
    return (
      <p className="text-sm text-muted-foreground">
        New hires you work with during their first 10 days show up here.
      </p>
    );
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3 flex-wrap">
        <Select value={who} onValueChange={setWho}>
          <SelectTrigger className="h-9 min-w-[220px]">
            <SelectValue placeholder="Choose a new hire" />
          </SelectTrigger>
          <SelectContent>
            {trainees.map((t) => (
              <SelectItem key={t.id} value={t.id}>
                {t.name} (hired {t.hire_date})
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <RangeSelect value={days} onChange={setDays} />
      </div>
      {who && <PersonResults userId={who} days={days} />}
    </div>
  );
}

function PersonResults({ userId, days }: { userId: string; days: string }) {
  const data = useResults((from) => fetchPersonRatings(userId, from), days, [userId]);
  return data ? <ResultsView data={data} emptyText="No ratings in this period." /> : <Loading />;
}

function Loading() {
  return <p className="text-sm text-muted-foreground">Loading…</p>;
}

// ---------- Admin overview ----------

function OverviewTab() {
  const [days, setDays] = useState("90");
  const [people, setPeople] = useState<OverviewPerson[] | null>(null);
  const [who, setWho] = useState<string | null>(null);
  useEffect(() => {
    setPeople(null);
    setWho(null);
    fetchRatingsOverview(rangeFrom(days))
      .then((r) => setPeople(r.people))
      .catch((err) => toast.error(errMsg(err, "Could not load the overview")));
  }, [days]);
  const columns = useMemo(() => {
    const names: string[] = [];
    for (const p of people ?? []) for (const c of p.categories) if (!names.includes(c.name)) names.push(c.name);
    return names;
  }, [people]);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <p className="text-sm text-muted-foreground">
          Everyone rated in this period. Click a name to see each rating and who gave it.
        </p>
        <RangeSelect value={days} onChange={setDays} />
      </div>
      {!people ? (
        <Loading />
      ) : people.length === 0 ? (
        <p className="text-sm text-muted-foreground">No ratings in this period yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50">
              <tr>
                <th className="text-left p-2">Name</th>
                <th className="text-left p-2">Position</th>
                <th className="text-right p-2">Ratings</th>
                <th className="text-right p-2">Overall</th>
                {columns.map((c) => (
                  <th key={c} className="text-right p-2">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {people.map((p) => (
                <tr
                  key={p.user_id}
                  className={cn("border-t cursor-pointer hover:bg-muted/40", who === p.user_id && "bg-muted/60")}
                  onClick={() => setWho(p.user_id === who ? null : p.user_id)}
                >
                  <td className="p-2 font-medium text-primary underline-offset-2 hover:underline">{p.name}</td>
                  <td className="p-2 text-muted-foreground">{p.position}</td>
                  <td className="p-2 text-right">{p.count}</td>
                  <td className="p-2 text-right font-semibold">{p.overall ?? "—"}</td>
                  {columns.map((c) => (
                    <td key={c} className="p-2 text-right">
                      {p.categories.find((x) => x.name === c)?.average ?? "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {who && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">{people?.find((p) => p.user_id === who)?.name}</CardTitle>
          </CardHeader>
          <CardContent>
            <PersonResults userId={who} days={days} />
          </CardContent>
        </Card>
      )}
    </div>
  );
}

// ---------- Admin settings ----------

const PERIOD_LABELS: Record<RatingPeriod, string> = { day: "Daily", week: "Weekly", month: "Monthly" };

function SettingsTab() {
  const [s, setS] = useState<RatingSettings | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    fetchRatingSettings()
      .then(setS)
      .catch((err) => toast.error(errMsg(err, "Could not load the settings")));
  }, []);
  if (!s) return <Loading />;

  const togglePeriod = (kind: RatingKind, p: RatingPeriod, on: boolean) =>
    setS({
      ...s,
      frequencies: {
        ...s.frequencies,
        [kind]: on ? [...s.frequencies[kind], p] : s.frequencies[kind].filter((x) => x !== p),
      },
    });
  const setCat = (i: number, patch: Partial<RatingSettings["categories"][number]>) =>
    setS({ ...s, categories: s.categories.map((c, j) => (j === i ? { ...c, ...patch } : c)) });

  const save = async () => {
    if (s.categories.some((c) => !c.name.trim())) {
      toast.error("Every category needs a name.");
      return;
    }
    setSaving(true);
    try {
      setS(
        await saveRatingSettings({
          manager_id: s.manager_id,
          frequencies: s.frequencies,
          categories: s.categories,
        }),
      );
      toast.success("Rating settings saved");
    } catch (err) {
      toast.error(errMsg(err, "Could not save the settings"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Manager</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="text-sm text-muted-foreground">Every employee can rate this person.</p>
          <Select value={s.manager_id ?? ""} onValueChange={(v) => setS({ ...s, manager_id: v || null })}>
            <SelectTrigger className="h-9 max-w-xs">
              <SelectValue placeholder="Choose the manager" />
            </SelectTrigger>
            <SelectContent>
              {s.employees.map((e) => (
                <SelectItem key={e.id} value={e.id}>
                  {e.name}
                  {e.position ? ` (${e.position})` : ""}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">How often</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">
            How often each person can be rated by the same person. Tick more than one to have both (for example
            weekly and monthly). None ticked turns that kind of rating off.
          </p>
          {s.kinds.map((k) => (
            <div key={k.id} className="flex items-center gap-4 flex-wrap">
              <span className="w-44 text-sm font-medium">{k.label}</span>
              {(["day", "week", "month"] as RatingPeriod[]).map((p) => (
                <label key={p} className="flex items-center gap-1.5 text-sm">
                  <Checkbox
                    checked={s.frequencies[k.id].includes(p)}
                    onCheckedChange={(v) => togglePeriod(k.id, p, v === true)}
                  />
                  {PERIOD_LABELS[p]}
                </label>
              ))}
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Categories</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            What people are rated on, and for whom it's asked. Turning a category off keeps its past ratings.
          </p>
          {s.categories.map((c, i) => (
            <div key={c.id ?? `new-${i}`} className="rounded-lg border p-3 space-y-2">
              <div className="flex items-center gap-3 flex-wrap">
                <Input
                  value={c.name}
                  maxLength={80}
                  onChange={(e) => setCat(i, { name: e.target.value })}
                  className="h-9 max-w-xs"
                />
                <label className="flex items-center gap-1.5 text-sm">
                  <Checkbox checked={c.active} onCheckedChange={(v) => setCat(i, { active: v === true })} />
                  Active
                </label>
                {!c.id && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setS({ ...s, categories: s.categories.filter((_, j) => j !== i) })}
                  >
                    Remove
                  </Button>
                )}
              </div>
              <div className="flex gap-4 flex-wrap">
                {s.kinds.map((k) => (
                  <label key={k.id} className="flex items-center gap-1.5 text-sm">
                    <Checkbox
                      checked={c.applies_to.includes(k.id)}
                      onCheckedChange={(v) =>
                        setCat(i, {
                          applies_to: v === true ? [...c.applies_to, k.id] : c.applies_to.filter((x) => x !== k.id),
                        })
                      }
                    />
                    {k.label}
                  </label>
                ))}
              </div>
            </div>
          ))}
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              setS({
                ...s,
                categories: [...s.categories, { name: "", applies_to: s.kinds.map((k) => k.id), active: true }],
              })
            }
          >
            Add category
          </Button>
        </CardContent>
      </Card>

      <Button onClick={save} disabled={saving}>
        {saving ? "Saving…" : "Save settings"}
      </Button>
    </div>
  );
}

// ---------- Page ----------

export default function RatingsPage() {
  useDocumentTitle("Ratings");
  const [home, setHome] = useState<RatingsHome | null>(null);
  const [tab, setTab] = useState<string>("");

  const load = useCallback(async () => {
    try {
      const h = await fetchRatingsHome();
      setHome(h);
      setTab((t) => t || (h.can_rate ? "rate" : h.is_admin ? "overview" : h.has_profile ? "mine" : ""));
    } catch (err) {
      toast.error(errMsg(err, "Could not load ratings"));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const toRate = home?.todo.filter((i) => !i.done).length ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Ratings</h1>
        <p className="text-sm text-muted-foreground max-w-3xl">
          Rate the people you work with on Teamwork, Punctuality, Efficiency and Quality. Ratings are anonymous: the
          person rated sees their averages and comments, not who wrote them.
        </p>
      </div>
      {!home ? (
        <Loading />
      ) : (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="flex-wrap h-auto">
            {home.can_rate && (
              <TabsTrigger value="rate">
                Rate{" "}
                {toRate > 0 && (
                  <Badge variant="secondary" className="ml-1.5">
                    {toRate}
                  </Badge>
                )}
              </TabsTrigger>
            )}
            {home.has_profile && <TabsTrigger value="mine">My results</TabsTrigger>}
            {home.is_team_leader && <TabsTrigger value="trainees">My trainees</TabsTrigger>}
            {home.is_admin && <TabsTrigger value="overview">Overview</TabsTrigger>}
            {home.is_admin && <TabsTrigger value="settings">Settings</TabsTrigger>}
          </TabsList>
          {home.can_rate && (
            <TabsContent value="rate" className="pt-4">
              <RateTab home={home} reload={load} />
            </TabsContent>
          )}
          {home.has_profile && (
            <TabsContent value="mine" className="pt-4">
              <MyResultsTab />
            </TabsContent>
          )}
          {home.is_team_leader && (
            <TabsContent value="trainees" className="pt-4">
              <TraineesTab />
            </TabsContent>
          )}
          {home.is_admin && (
            <TabsContent value="overview" className="pt-4">
              <OverviewTab />
            </TabsContent>
          )}
          {home.is_admin && (
            <TabsContent value="settings" className="pt-4">
              <SettingsTab />
            </TabsContent>
          )}
        </Tabs>
      )}
    </div>
  );
}
