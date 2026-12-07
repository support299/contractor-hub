"""A contractor's upcoming visits with their estimated pay (Peter: contractors see their
schedule 4 weeks ahead and what they can expect for each job).

Uses the same rules as Contractor Pay. It's an estimate: the visit isn't invoiced yet,
the team can change, and tips aren't known in advance.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from hub.models import HubClientPayRule, HubPayOverride, HubPayVisit, HubUser
from hub.services import contractor_pay as pay

WEEKS_AHEAD = 4  # after the current week (Peter, 2026-12-07)
_HIDDEN_STATUSES = ("DELETED", "UNSCHEDULED")


def schedule_range(today: date) -> tuple[date, date]:
    return today, pay.week_start(today) + timedelta(days=7 * (WEEKS_AHEAD + 1) - 1)


def schedule_for(user: HubUser, today: date | None = None) -> dict:
    today = today or pay.toronto_today()
    start, end = schedule_range(today)
    visits = list(
        HubPayVisit.objects.filter(assignees=user, visit_date__gte=start, visit_date__lte=end)
        .exclude(status__in=_HIDDEN_STATUSES)
        .prefetch_related("assignees")
        .order_by("visit_date", "client_name")
    )
    by_id = {str(v.id): v for v in visits}
    clients = {v.client_jobber_id for v in visits if v.client_jobber_id}
    rules = {r.client_jobber_id: r for r in HubClientPayRule.objects.filter(client_jobber_id__in=clients)}
    overrides = {
        (o.visit_id, o.contractor_id): o
        for o in HubPayOverride.objects.filter(visit__in=visits, contractor=user)
    }

    out = []
    for row in pay._visit_rows(visits, rules, overrides):
        if row["type"] != "pay" or row["contractor_id"] != str(user.id):
            continue
        visit = by_id[row["visit_id"]]
        priced = row["pay_rule"] is not None and "missing_percent" not in row["flags"]
        estimate = pay._due(row["basis"], visit) if priced else None
        out.append(
            {
                "visit_id": row["visit_id"],
                "date": row["date"],
                "week_start": pay.week_start(visit.visit_date).isoformat(),
                "client_name": row["client_name"],
                "job_title": row["job_title"],
                "visit_status": row["visit_status"],
                "headcount": row["headcount"],
                "team": row["team"],
                "estimated_pay": pay._s(estimate) if estimate is not None else None,
                "internal": visit.internal,
            }
        )

    weeks: dict[str, dict] = {}
    for item in out:
        w = weeks.setdefault(item["week_start"], {"week_start": item["week_start"], "visits": 0, "estimated_pay": Decimal("0")})
        w["visits"] += 1
        if item["estimated_pay"] is not None:
            w["estimated_pay"] += Decimal(item["estimated_pay"])
    return {
        "contractor_id": str(user.id),
        "contractor_name": user.name,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "visits": out,
        "weeks": [
            {**w, "estimated_pay": pay._s(w["estimated_pay"])} for w in sorted(weeks.values(), key=lambda w: w["week_start"])
        ],
    }
