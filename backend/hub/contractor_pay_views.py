"""Admin API for contractor pay: the week view, paying a week, client rules, per-visit
overrides, restock deductions and the change log. Reading needs admin; changing needs
the contractor-pay permission (see permissions.user_can_change_contractor_pay)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db.models import Count, Max
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    HubClientPayRule,
    HubPayChangeLog,
    HubPayDeduction,
    HubPayOverride,
    HubPayVisit,
    HubPayWeek,
    HubUser,
)
from .permissions import (
    CanChangeContractorPay,
    HubStaffAccess,
    IsAdminRole,
    user_can_change_contractor_pay,
    user_is_hub_admin,
)
from .services import contractor_pay as pay
from .services import contractor_hours
from .services import pay_email

MAX_AMOUNT = Decimal("100000")


def _bad(message: str, code=status.HTTP_400_BAD_REQUEST) -> Response:
    return Response({"detail": message}, status=code)


def _amount(value, field: str, *, allow_zero: bool = True) -> Decimal:
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        raise pay.PayError(f"{field} must be a number.")
    if not d.is_finite() or d < 0 or d >= MAX_AMOUNT or (not allow_zero and d == 0):
        raise pay.PayError(f"{field} must be {'0 or more' if allow_zero else 'more than 0'}.")
    return d.quantize(pay.CENT)


def _date(value, field: str) -> date:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        raise pay.PayError(f"{field} must be a date (YYYY-MM-DD).")


def _by_id(model, value):
    try:
        return model.objects.filter(id=uuid.UUID(str(value))).first()
    except (ValueError, TypeError, AttributeError):
        return None


def _contractor(value) -> HubUser:
    user = _by_id(HubUser, value)
    if user is None or user.role != HubUser.Role.CONTRACTOR:
        raise pay.PayError("Choose a contractor.")
    return user


class _PayView(APIView):
    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [IsAdminRole()]
        return [IsAdminRole(), CanChangeContractorPay()]

    def handle_exception(self, exc):
        if isinstance(exc, pay.PayError):
            return _bad(str(exc))
        return super().handle_exception(exc)


class ContractorPayWeekView(_PayView):
    """GET /api/contractor-pay/?week=YYYY-MM-DD (any day in the week; default last week)."""

    def get(self, request):
        today = pay.toronto_today()
        day = _date(request.query_params["week"], "week") if request.query_params.get("week") else today - timedelta(days=7)
        ws = pay.week_start(day)
        we = ws + timedelta(days=6)
        rows = pay.build_rows(ws, we)
        summary = pay.summarize(rows)
        hours = contractor_hours.hours_by_contractor(
            ws, we, [c["contractor_id"] for c in summary["by_contractor"]]
        )
        for c in summary["by_contractor"]:
            h = hours.get(c["contractor_id"], Decimal("0"))
            earned = Decimal(c["pay"]) + Decimal(c["tips"]) + Decimal(c["adjustments"])
            rate = contractor_hours.hourly_rate(earned, h)
            c["hours"] = pay._s(h)
            c["hourly_rate"] = pay._s(rate) if rate is not None else None
        week = HubPayWeek.objects.select_related("paid_by").filter(week_start=ws).first()
        contractors = HubUser.objects.filter(role=HubUser.Role.CONTRACTOR).order_by("name")
        return Response(
            {
                "week_start": ws.isoformat(),
                "week_end": we.isoformat(),
                "pay_day": (we + timedelta(days=6)).isoformat(),
                "paid": week is not None,
                "paid_at": week.paid_at.isoformat() if week else None,
                "paid_by": week.paid_by.name if week and week.paid_by else None,
                "can_edit": user_can_change_contractor_pay(request.user),
                "week_over": we < today,
                "rules": pay.RULES_TEXT,
                "summary": summary,
                "rows": rows,
                "contractors": [
                    {
                        "id": str(c.id),
                        "name": c.name,
                        "status": c.status,
                        "percent": pay._s(c.contractor_percent),
                        "supplies_deduction": pay._s(c.supplies_deduction),
                    }
                    for c in contractors
                ],
            }
        )


class ContractorPayMarkPaidView(_PayView):
    """POST /api/contractor-pay/weeks/<YYYY-MM-DD>/paid/"""

    def post(self, request, week):
        pay.mark_week_paid(_date(week, "week"), request)
        return Response({"paid": True})


class ClientPayRulesView(_PayView):
    """GET: rules + clients seen on visits. POST: create or replace a client's rule."""

    def get(self, request):
        rules = HubClientPayRule.objects.select_related("changed_by")
        # One entry per client even if its name changed between visits.
        clients = (
            HubPayVisit.objects.exclude(client_jobber_id="")
            .values("client_jobber_id")
            .annotate(client_name=Max("client_name"), visits=Count("id"))
            .order_by("client_name")
        )
        return Response(
            {
                "rules": [
                    {
                        "id": str(r.id),
                        "client_jobber_id": r.client_jobber_id,
                        "client_name": r.client_name,
                        "rule": r.rule,
                        "fixed_amount": pay._s(r.fixed_amount),
                        "note": r.note,
                        "changed_by": r.changed_by.name if r.changed_by else None,
                        "updated_at": r.updated_at.isoformat(),
                    }
                    for r in rules
                ],
                "clients": list(clients),
            }
        )

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        client_id = str(data.get("client_jobber_id") or "").strip()
        if not client_id:
            raise pay.PayError("Choose a client.")
        rule = str(data.get("rule") or "")
        if rule not in HubClientPayRule.Rule.values:
            raise pay.PayError("Rule must be percent or fixed.")
        fixed = (
            _amount(data.get("fixed_amount"), "Fixed amount", allow_zero=False)
            if rule == HubClientPayRule.Rule.FIXED
            else None
        )
        name = str(data.get("client_name") or "").strip()[:255] or (
            HubPayVisit.objects.filter(client_jobber_id=client_id)
            .values_list("client_name", flat=True)
            .first()
            or ""
        )
        obj, created = HubClientPayRule.objects.update_or_create(
            client_jobber_id=client_id,
            defaults={
                "client_name": name,
                "rule": rule,
                "fixed_amount": fixed,
                "note": str(data.get("note") or "").strip(),
                "changed_by": pay.actor(request),
            },
        )
        pay.log_change(
            request,
            "client_rule.set",
            {"client": name, "client_jobber_id": client_id, "rule": rule, "fixed_amount": fixed},
        )
        return Response({"id": str(obj.id)}, status=status.HTTP_201_CREATED if created else 200)


class ClientPayRuleDetailView(_PayView):
    def delete(self, request, pk):
        rule = HubClientPayRule.objects.filter(id=pk).first()
        if rule is None:
            return _bad("Not found.", status.HTTP_404_NOT_FOUND)
        pay.log_change(
            request, "client_rule.removed", {"client": rule.client_name, "rule": rule.rule}
        )
        rule.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PayOverridesView(_PayView):
    """POST {visit_id, contractor_id, amount, reason}: set a contractor's pay on a visit."""

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        visit = _by_id(HubPayVisit, data.get("visit_id"))
        if visit is None:
            raise pay.PayError("Visit not found.")
        contractor = _contractor(data.get("contractor_id"))
        if not visit.assignees.filter(id=contractor.id).exists():
            raise pay.PayError("That contractor isn't on this visit.")
        amount = _amount(data.get("amount"), "Amount")
        reason = str(data.get("reason") or "").strip()
        if not reason:
            raise pay.PayError("Give a reason for the change.")
        pay.ensure_week_open(visit.visit_date)
        HubPayOverride.objects.update_or_create(
            visit=visit,
            contractor=contractor,
            defaults={"amount": amount, "reason": reason, "changed_by": pay.actor(request)},
        )
        pay.log_change(
            request,
            "override.set",
            {
                "visit": visit.jobber_visit_id,
                "client": visit.client_name,
                "date": visit.visit_date,
                "contractor": contractor.name,
                "amount": amount,
                "reason": reason,
            },
        )
        return Response({"saved": True})


class PayOverrideDetailView(_PayView):
    def delete(self, request, pk):
        override = HubPayOverride.objects.select_related("visit", "contractor").filter(id=pk).first()
        if override is None:
            return _bad("Not found.", status.HTTP_404_NOT_FOUND)
        pay.ensure_week_open(override.visit.visit_date)
        pay.log_change(
            request,
            "override.removed",
            {
                "visit": override.visit.jobber_visit_id,
                "contractor": override.contractor.name,
                "amount": override.amount,
            },
        )
        override.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


RENTAL_UNITS = {"day": ("day", "days", 31), "week": ("week", "weeks", 5)}


def _rental(data) -> tuple[Decimal, str]:
    """Car rental: rate × days or weeks. Returns the amount and its description."""
    unit = str(data.get("unit") or "").strip().lower()
    if unit not in RENTAL_UNITS:
        raise pay.PayError("Choose daily or weekly.")
    one, many, most = RENTAL_UNITS[unit]
    try:
        quantity = int(str(data.get("quantity") or "").strip())
    except ValueError:
        raise pay.PayError(f"Enter how many {many}.")
    if not 1 <= quantity <= most:
        raise pay.PayError(f"Enter between 1 and {most} {many}.")
    rate = _amount(data.get("rate"), f"Rate per {one}", allow_zero=False)
    amount = (rate * quantity).quantize(pay.CENT)
    if amount >= MAX_AMOUNT:
        raise pay.PayError("That amount is too large.")
    return amount, f"{quantity} {one if quantity == 1 else many} × ${rate}"


class RestocksView(_PayView):
    """POST a deduction for that date's week.
    Restock / other: {contractor_id, kind, amount, date, note} (note required).
    Car rental: {contractor_id, kind: "car_rental", unit: "day"|"week", quantity, rate, date, note?}."""

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        contractor = _contractor(data.get("contractor_id"))
        kind = str(data.get("kind") or HubPayDeduction.Kind.RESTOCK).strip()
        if kind not in HubPayDeduction.Kind.values:
            raise pay.PayError("Choose the type of deduction.")
        day = _date(data.get("date"), "Date")
        note = str(data.get("note") or "").strip()
        if kind == HubPayDeduction.Kind.CAR_RENTAL:
            amount, detail = _rental(data)
            note = f"{detail} · {note}" if note else detail
        else:
            amount = _amount(data.get("amount"), "Amount", allow_zero=False)
            if not note:
                raise pay.PayError(
                    "Say what was restocked." if kind == HubPayDeduction.Kind.RESTOCK else "Say what it's for."
                )
        pay.ensure_week_open(day)
        d = HubPayDeduction.objects.create(
            contractor=contractor, kind=kind, amount=amount, date=day, note=note, created_by=pay.actor(request)
        )
        pay.log_change(
            request,
            f"{'restock' if kind == HubPayDeduction.Kind.RESTOCK else 'deduction'}.added",
            {"contractor": contractor.name, "kind": kind, "amount": amount, "date": day, "note": note},
        )
        return Response({"id": str(d.id)}, status=status.HTTP_201_CREATED)


class RestockDetailView(_PayView):
    def delete(self, request, pk):
        d = HubPayDeduction.objects.select_related("contractor").filter(id=pk).first()
        if d is None:
            return _bad("Not found.", status.HTTP_404_NOT_FOUND)
        pay.ensure_week_open(d.date)
        pay.log_change(
            request,
            f"{'restock' if d.kind == HubPayDeduction.Kind.RESTOCK else 'deduction'}.removed",
            {"contractor": d.contractor.name, "kind": d.kind, "amount": d.amount, "date": d.date, "note": d.note},
        )
        d.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PayChangeLogView(_PayView):
    def get(self, request):
        entries = HubPayChangeLog.objects.select_related("changed_by")[:200]
        return Response(
            [
                {
                    "at": e.created_at.isoformat(),
                    "by": e.changed_by.name if e.changed_by else None,
                    "action": e.action,
                    "detail": e.detail,
                }
                for e in entries
            ]
        )


def _paid_week_start(week) -> date:
    ws = _date(week, "week")
    if ws != pay.week_start(ws):
        raise pay.PayError("A pay week starts on a Sunday.")
    pay_email.paid_week(ws)
    return ws


class PayEmailsView(_PayView):
    """GET /api/contractor-pay/weeks/<week>/emails/ : who gets a pay email, and who already has."""

    def get(self, request, week):
        ws = _paid_week_start(week)
        return Response(
            {
                "week_start": ws.isoformat(),
                "from": settings.GHL_PAY_EMAIL_FROM,
                "contractors": pay_email.week_overview(ws),
            }
        )


class PayEmailView(_PayView):
    """GET  .../emails/<contractor_id>/ : preview.
    POST .../emails/<contractor_id>/ : send. {"test": true} sends it to you instead."""

    def _contractor(self, contractor_id) -> HubUser:
        user = HubUser.objects.filter(id=contractor_id).first()
        if user is None:
            raise pay.PayError("Contractor not found.")
        return user

    def get(self, request, week, contractor_id):
        ws = _paid_week_start(week)
        email = pay_email.build_email(ws, self._contractor(contractor_id))
        return Response({k: email[k] for k in ("to", "from", "subject", "html")})

    def post(self, request, week, contractor_id):
        ws = _paid_week_start(week)
        test = request.data.get("test") is True
        pay_email.send(ws, self._contractor(contractor_id), request, test=test)
        return Response({"sent": True, "test": test})


class ContractorEarningsView(APIView):
    """GET /api/contractor-pay/earnings/?from=YYYY-MM-DD&to=YYYY-MM-DD
    Contractor earnings for the dashboard: pay + tips + adjustments - deductions, same as
    the Contractor Pay totals. Admins get every contractor; a contractor gets only their own."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        try:
            start = _date(request.query_params["from"], "from") if request.query_params.get("from") else None
            end = _date(request.query_params["to"], "to") if request.query_params.get("to") else None
        except pay.PayError as exc:
            return _bad(str(exc))
        if start and end and end < start:
            return _bad("'to' is before 'from'.")
        me = pay.actor(request)
        is_admin = user_is_hub_admin(request.user)
        if not is_admin and (me is None or me.role != HubUser.Role.CONTRACTOR):
            return Response({"by_contractor": {}, "tips_by_contractor": {}})
        rows = pay.summarize(pay.build_rows(start, end))["by_contractor"]
        if not is_admin:
            rows = [c for c in rows if c["contractor_id"] == str(me.id)]
        return Response(
            {
                "by_contractor": {c["contractor_id"]: c["total"] for c in rows},
                "tips_by_contractor": {c["contractor_id"]: c["tips"] for c in rows},
            }
        )
