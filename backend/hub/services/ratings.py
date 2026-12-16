"""Staff ratings (Peter, 2026-12-15).

- Technicians rate the team leaders they worked with.
- Team leaders rate the technicians they worked with, and new hires once a day during
  their first 10 days (from the hire date).
- Every employee rates the manager (Cassidy).
- Employees only (no contractors). Nobody rates themselves; one rating per person per period.
- "Worked with" = on the same Jobber visit in that period.
- Anonymous to the person rated (they see averages and comments). Admins see who rated,
  except on ratings about themselves. Team leaders see the trainee ratings of new hires
  they worked with during the training period.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction

from hub.models import (
    HubPayVisit,
    HubRating,
    HubRatingCategory,
    HubRatingConfig,
    HubUser,
    normalize_lock_in_position,
)
from hub.services import contractor_pay as pay

TRAINING_DAYS = 10
KINDS = ("team_leader", "technician", "trainee", "manager")
KIND_LABELS = {
    "team_leader": "Team leader",
    "technician": "Technician",
    "trainee": "New hire (training)",
    "manager": "Manager",
}
PERIODS = ("day", "week", "month")
DEFAULT_FREQUENCIES = {
    "team_leader": ["week"],
    "technician": ["week"],
    "trainee": ["day"],
    "manager": ["week"],
}
DEFAULT_CATEGORIES = [
    ("Teamwork", list(KINDS)),
    ("Punctuality", list(KINDS)),
    ("Efficiency", list(KINDS)),
    ("Quality", list(KINDS)),
    ("Resourcefulness", ["team_leader", "manager"]),
]
# Same texts as migration 0024 (Peter edits them in Ratings > Settings).
STARTER_DESCRIPTIONS = {
    "Teamwork": "Helps the team, shares the work fairly, communicates clearly and is respectful.",
    "Punctuality": "Arrives on time, is ready to start, and respects break and finish times.",
    "Efficiency": "Works at a good pace, stays organised and finishes jobs within the planned time.",
    "Quality": "The cleaning meets our standards: thorough, detailed and nothing missed.",
    "Resourcefulness": "Finds solutions when something unexpected happens and handles problems calmly.",
}
_HIDDEN_VISITS = ("DELETED", "UNSCHEDULED")
_OFFICE_WORDS = ("manager", "supervisor")


# ---------- setup ----------


def ensure_categories() -> None:
    if HubRatingCategory.objects.exists():
        return
    with transaction.atomic():
        if HubRatingCategory.objects.select_for_update().exists():
            return
        for i, (name, kinds) in enumerate(DEFAULT_CATEGORIES):
            HubRatingCategory.objects.create(
                name=name, applies_to=kinds, sort_order=i, description=STARTER_DESCRIPTIONS.get(name, "")
            )


def get_config() -> HubRatingConfig:
    """Always the row with id 1, so two first visits at once can't create two."""
    cfg = HubRatingConfig.objects.select_related("manager").filter(pk=1).first()
    if cfg is None:
        manager = (
            HubUser.objects.filter(status="active", position__iexact="Production Manager")
            .order_by("created_at")
            .first()
        )
        try:
            with transaction.atomic():
                HubRatingConfig.objects.create(pk=1, manager=manager, frequencies=dict(DEFAULT_FREQUENCIES))
        except IntegrityError:
            pass  # someone else just created it
        cfg = HubRatingConfig.objects.select_related("manager").get(pk=1)
    return cfg


def frequencies(cfg: HubRatingConfig) -> dict[str, list[str]]:
    out = {}
    for kind in KINDS:
        vals = (cfg.frequencies or {}).get(kind)
        if not isinstance(vals, list):
            vals = DEFAULT_FREQUENCIES[kind]
        out[kind] = [p for p in PERIODS if p in vals]
    return out


def categories_for(kind: str, cats=None) -> list[HubRatingCategory]:
    cats = cats if cats is not None else list(HubRatingCategory.objects.filter(active=True))
    return [c for c in cats if c.active and kind in (c.applies_to or [])]


# ---------- who is who ----------


def is_team_leader(u: HubUser) -> bool:
    return normalize_lock_in_position(u.position or "").lower() == "team leader"


def is_technician(u: HubUser, manager_id=None) -> bool:
    if u.role != HubUser.Role.EMPLOYEE or u.status != "active" or u.id == manager_id:
        return False
    pos = (u.position or "").lower()
    return not is_team_leader(u) and not any(w in pos for w in _OFFICE_WORDS)


def training_window(u: HubUser) -> tuple[date, date] | None:
    if not u.hire_date:
        return None
    return u.hire_date, u.hire_date + timedelta(days=TRAINING_DAYS - 1)


def in_training(u: HubUser, start: date, end: date) -> bool:
    w = training_window(u)
    return bool(w and w[0] <= end and w[1] >= start)


# ---------- periods ----------


def period_start(period: str, d: date) -> date:
    if period == "day":
        return d
    if period == "week":
        return pay.week_start(d)
    return d.replace(day=1)


def period_end(period: str, start: date) -> date:
    if period == "day":
        return start
    if period == "week":
        return start + timedelta(days=6)
    return start.replace(day=calendar.monthrange(start.year, start.month)[1])


def open_periods(period: str, today: date) -> list[date]:
    """The current period and the one before, so last week can still be rated on Monday."""
    cur = period_start(period, today)
    return [cur, period_start(period, cur - timedelta(days=1))]


def period_label(period: str, start: date) -> str:
    if period == "week":
        end = period_end("week", start)
        return f"Week of {start.strftime('%b')} {start.day} – {end.strftime('%b')} {end.day}"
    return start.strftime("%B %Y")


def _label(period: str, start: date) -> str:
    # %-d isn't available on Windows; build day labels by hand.
    if period == "day":
        return f"{start.strftime('%a, %b')} {start.day}"
    return period_label(period, start)


# ---------- what can I rate ----------


def _coworkers(me: HubUser, start: date, end: date) -> set:
    visits = (
        HubPayVisit.objects.filter(assignees=me, visit_date__gte=start, visit_date__lte=end)
        .exclude(status__in=_HIDDEN_VISITS)
        .values("id")
    )
    return set(HubUser.objects.filter(pay_visits__in=visits).values_list("id", flat=True)) - {me.id}


def can_rate(me: HubUser | None) -> bool:
    return bool(me and me.role == HubUser.Role.EMPLOYEE and me.status == "active")


def todo(me: HubUser, today: date | None = None) -> list[dict]:
    """Everyone `me` can rate right now, per kind and period, with done flags."""
    if not can_rate(me):
        return []
    today = today or pay.toronto_today()
    ensure_categories()
    cfg = get_config()
    freqs = frequencies(cfg)
    cats = list(HubRatingCategory.objects.filter(active=True))
    manager_id = cfg.manager_id
    me_tl = is_team_leader(me)
    me_tech = is_technician(me, manager_id)

    people = {
        u.id: u
        for u in HubUser.objects.filter(role=HubUser.Role.EMPLOYEE, status="active").exclude(id=me.id)
    }
    manager = cfg.manager if cfg.manager and cfg.manager.status == "active" else None
    done = set(
        HubRating.objects.filter(rater=me, period_start__gte=today - timedelta(days=70)).values_list(
            "ratee_id", "kind", "period", "period_start"
        )
    )
    cowork_cache: dict = {}

    def coworkers(start, end):
        key = (start, end)
        if key not in cowork_cache:
            cowork_cache[key] = _coworkers(me, start, end)
        return cowork_cache[key]

    items = []

    def add(u, kind, period, start):
        kind_cats = categories_for(kind, cats)
        if not kind_cats:
            return
        extra = ""
        if kind == "trainee":
            w = training_window(u)
            if period == "day" and w:
                extra = f"Training day {(start - w[0]).days + 1} of {TRAINING_DAYS}"
        items.append(
            {
                "ratee_id": str(u.id),
                "ratee_name": u.name,
                "ratee_position": u.position or "",
                "kind": kind,
                "kind_label": KIND_LABELS[kind],
                "period": period,
                "period_start": start.isoformat(),
                "period_label": _label(period, start),
                "note": extra,
                "current": start == period_start(period, today),
                "done": (u.id, kind, period, start) in done,
                "categories": [
                    {"id": str(c.id), "name": c.name, "description": c.description} for c in kind_cats
                ],
            }
        )

    for kind in KINDS:
        for period in freqs[kind]:
            for start in open_periods(period, today):
                end = min(period_end(period, start), today)
                if kind == "manager":
                    if manager and manager.id != me.id:
                        add(manager, kind, period, start)
                    continue
                if kind == "team_leader" and not me_tech:
                    continue
                if kind in ("technician", "trainee") and not me_tl:
                    continue
                for uid in coworkers(start, end):
                    u = people.get(uid)
                    if u is None:
                        continue
                    if kind == "team_leader" and is_team_leader(u):
                        add(u, kind, period, start)
                    elif kind == "technician" and is_technician(u, manager_id):
                        if not in_training(u, start, period_end(period, start)):
                            add(u, kind, period, start)
                    elif kind == "trainee" and is_technician(u, manager_id):
                        if in_training(u, start, end):
                            add(u, kind, period, start)

    items.sort(key=lambda i: (i["done"], not i["current"], i["kind"], i["ratee_name"]))
    return items


class RatingError(ValueError):
    pass


def submit(me: HubUser, data: dict, today: date | None = None) -> HubRating:
    ratee_id = str(data.get("ratee_id") or "")
    kind = data.get("kind")
    period = data.get("period")
    start = str(data.get("period_start") or "")
    match = next(
        (
            i
            for i in todo(me, today)
            if i["ratee_id"] == ratee_id
            and i["kind"] == kind
            and i["period"] == period
            and i["period_start"] == start
        ),
        None,
    )
    if match is None:
        raise RatingError("You can't rate this person for this period.")
    if match["done"]:
        raise RatingError("You already rated this person for this period.")

    raw = data.get("scores") or {}
    if not isinstance(raw, dict):
        raise RatingError("Scores are missing.")
    scores = []
    for c in match["categories"]:
        try:
            v = int(raw.get(c["id"]))
        except (TypeError, ValueError):
            raise RatingError(f"Please rate {c['name']}.") from None
        if not 1 <= v <= 5:
            raise RatingError(f"Please rate {c['name']} from 1 to 5 stars.")
        scores.append({"category_id": c["id"], "name": c["name"], "score": v})
    comment = str(data.get("comment") or "").strip()[:2000]

    try:
        with transaction.atomic():
            return HubRating.objects.create(
                rater=me,
                ratee_id=ratee_id,
                kind=kind,
                period=period,
                period_start=date.fromisoformat(start),
                scores=scores,
                comment=comment,
            )
    except Exception as exc:  # unique constraint: double click / two tabs
        if HubRating.objects.filter(
            rater=me, ratee_id=ratee_id, kind=kind, period=period, period_start=start
        ).exists():
            raise RatingError("You already rated this person for this period.") from exc
        raise


# ---------- results ----------


def _avg(values: list[int]) -> str | None:
    if not values:
        return None
    return str((Decimal(sum(values)) / len(values)).quantize(Decimal("0.1"), ROUND_HALF_UP))


def _category_names() -> dict[str, str]:
    return {str(c.id): c.name for c in HubRatingCategory.objects.all()}


def _score_name(s: dict, names: dict[str, str]) -> str:
    # A renamed category keeps its history under its current name.
    return names.get(str(s.get("category_id") or ""), s.get("name") or "?")


def summarize(ratings, names: dict[str, str] | None = None) -> dict:
    names = names if names is not None else _category_names()
    by_cat: dict[str, list[int]] = defaultdict(list)
    for r in ratings:
        for s in r.scores or []:
            by_cat[_score_name(s, names)].append(int(s.get("score") or 0))
    all_scores = [v for vals in by_cat.values() for v in vals]
    return {
        "count": len(ratings),
        "overall": _avg(all_scores),
        "categories": [{"name": n, "average": _avg(v), "count": len(v)} for n, v in by_cat.items()],
    }


def _in_range(qs, start: date, end: date) -> list[HubRating]:
    """Ratings whose period overlaps start..end (a month starts up to 30 days before it ends)."""
    qs = qs.filter(period_start__gte=start - timedelta(days=31), period_start__lte=end)
    return [r for r in qs if period_end(r.period, r.period_start) >= start]


def trend(ratings, names: dict[str, str]) -> list[dict]:
    """Average per category for each week (by the week the rated period starts in), oldest first."""
    weeks: dict[date, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in ratings:
        wk = pay.week_start(r.period_start)
        for s in r.scores or []:
            weeks[wk][_score_name(s, names)].append(int(s.get("score") or 0))
    out = []
    for wk in sorted(weeks):
        cats = weeks[wk]
        out.append(
            {
                "week_start": wk.isoformat(),
                "label": f"{wk.strftime('%b')} {wk.day}",
                "overall": _avg([v for vals in cats.values() for v in vals]),
                "categories": {n: _avg(v) for n, v in cats.items()},
            }
        )
    return out


def results(ratee: HubUser, *, start: date, end: date, kinds=None, show_raters=False) -> dict:
    qs = HubRating.objects.filter(ratee=ratee)
    if kinds:
        qs = qs.filter(kind__in=kinds)
    ratings = _in_range(qs.select_related("rater"), start, end)
    names = _category_names()
    return {
        "user_id": str(ratee.id),
        "name": ratee.name,
        "position": ratee.position or "",
        "from": start.isoformat(),
        "to": end.isoformat(),
        "summary": summarize(ratings, names),
        "trend": trend(ratings, names),
        "ratings": [
            {
                "id": str(r.id),
                "kind": r.kind,
                "kind_label": KIND_LABELS.get(r.kind, r.kind),
                "period": r.period,
                "period_label": _label(r.period, r.period_start),
                "period_start": r.period_start.isoformat(),
                "scores": [{"name": _score_name(s, names), "score": s.get("score")} for s in r.scores or []],
                "comment": r.comment,
                # The exact time could give away who rated, so only admins get it.
                **({"rater_name": r.rater.name, "created_at": r.created_at.isoformat()} if show_raters else {}),
            }
            for r in ratings
        ],
    }


def overview(*, start: date, end: date) -> list[dict]:
    ratings = _in_range(HubRating.objects.all(), start, end)
    by_user = defaultdict(list)
    for r in ratings:
        by_user[r.ratee_id].append(r)
    users = {u.id: u for u in HubUser.objects.filter(id__in=by_user.keys())}
    names = _category_names()
    rows = [
        {"user_id": str(uid), "name": users[uid].name, "position": users[uid].position or "", **summarize(rs, names)}
        for uid, rs in by_user.items()
        if uid in users
    ]
    rows.sort(key=lambda r: r["name"].lower())
    return rows


def my_trainees(me: HubUser, today: date | None = None) -> list[HubUser]:
    """New hires `me` (a team leader) has actually worked with (up to today) during their
    training period. New team leaders and office staff aren't trainees."""
    if not (me and is_team_leader(me)):
        return []
    today = today or pay.toronto_today()
    manager_id = get_config().manager_id
    out = []
    candidates = HubUser.objects.filter(role=HubUser.Role.EMPLOYEE, hire_date__isnull=False).exclude(id=me.id)
    for u in candidates:
        if u.status == "active" and not is_technician(u, manager_id):
            continue
        if u.status != "active" and (is_team_leader(u) or any(w in (u.position or "").lower() for w in _OFFICE_WORDS)):
            continue
        w = training_window(u)
        if w and w[0] <= today and HubPayVisit.objects.filter(
            assignees=me, visit_date__gte=w[0], visit_date__lte=min(w[1], today)
        ).filter(assignees=u).exclude(status__in=_HIDDEN_VISITS).exists():
            out.append(u)
    out.sort(key=lambda u: u.name.lower())
    return out


# ---------- weekly reminder ----------

REMINDER_TYPE = "ratings_reminder"
RATINGS_PATH = "/admin/ratings"


def send_weekly_reminders(today: date | None = None) -> int:
    """Bell notification + email to every employee with ratings still to do. Never raises
    for one person; sent once per person per week (safe to run twice)."""
    from hub.services.notify import event_key_for, notify_user
    from hub.services.notify_email import send_user_notification_email

    today = today or pay.toronto_today()
    week = pay.week_start(today)
    sent = 0
    for u in HubUser.objects.filter(role=HubUser.Role.EMPLOYEE, status="active").order_by("name"):
        try:
            pending = [i for i in todo(u, today) if not i["done"]]
        except Exception:  # one bad record must not stop the others
            import logging

            logging.getLogger(__name__).exception("Rating reminder failed for %s", u.id)
            continue
        if not pending:
            continue
        names = list(dict.fromkeys(i["ratee_name"] for i in pending))
        who = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
        n = len(pending)
        title = "Ratings to do this week"
        body = (
            f"You have {n} rating{'s' if n != 1 else ''} to do ({who}). "
            "It only takes a minute: open Ratings in the Employee Hub. Ratings are anonymous."
        )
        key = event_key_for(REMINDER_TYPE, u.id, week.isoformat())
        notify_user(u, type=REMINDER_TYPE, title=title, body=body, link=RATINGS_PATH, event_key=key)
        # Peter asked for email too, so it doesn't follow the office alert-channel (email/SMS) setting.
        send_user_notification_email(
            u, event_key=f"{key}:email", title=title, body=body, link=RATINGS_PATH, always=True
        )
        sent += 1
    return sent
