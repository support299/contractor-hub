"""Contractor hours from Jobber timesheets (HubWorkHours, synced nightly by service-creator)
and the average hourly rate Peter wants in Contractor Pay and the pay email.

Hours = job time only (regular_hours). "General" (a timer not linked to a job) and drive
time are left out, because Peter asked for the time spent at the job.
Average hourly rate = what they earned before deductions (pay + tips + adjustments) ÷ hours.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db.models import Sum

from hub.models import HubWorkHours

ZERO = Decimal("0")
CENT = Decimal("0.01")


def hours_by_contractor(start: date, end: date, contractor_ids) -> dict[str, Decimal]:
    ids = [str(i) for i in contractor_ids]
    if not ids:
        return {}
    rows = (
        HubWorkHours.objects.filter(employee_id__in=ids, work_date__gte=start, work_date__lte=end)
        .values("employee_id")
        .annotate(hours=Sum("regular_hours"))
    )
    return {str(r["employee_id"]): (r["hours"] or ZERO) for r in rows}


def hourly_rate(earned: Decimal, hours: Decimal) -> Decimal | None:
    if not hours or hours <= 0:
        return None
    return (earned / hours).quantize(CENT)


def fmt_hours(hours: Decimal) -> str:
    """12.50 -> "12.5", 8.00 -> "8"."""
    text = format(hours.quantize(CENT), "f").rstrip("0").rstrip(".")
    return text or "0"
