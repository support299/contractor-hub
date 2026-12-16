"""Staff ratings API. See hub/services/ratings.py for the rules."""

import uuid
from datetime import date, timedelta

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import HubRatingCategory, HubUser
from .permissions import HubStaffAccess, user_is_hub_admin
from .services import contractor_pay as pay
from .services import ratings as svc

DEFAULT_RANGE_DAYS = 90


def _me(request):
    return getattr(request.user, "hub_profile", None)


def _range(request):
    today = pay.toronto_today()
    try:
        end = date.fromisoformat(request.query_params.get("to") or today.isoformat())
        start = date.fromisoformat(
            request.query_params.get("from") or (end - timedelta(days=DEFAULT_RANGE_DAYS)).isoformat()
        )
    except ValueError:
        return None
    if start > end or (end - start).days > 800:
        return None
    return start, end


def _bad(msg, code=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": msg}, status=code)


class RatingsView(APIView):
    """GET: who I can rate now. POST: submit one rating."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        me = _me(request)
        return Response(
            {
                "has_profile": me is not None,
                "can_rate": svc.can_rate(me),
                "is_team_leader": bool(me and svc.is_team_leader(me)),
                "is_admin": user_is_hub_admin(request.user),
                "todo": svc.todo(me) if me else [],
            }
        )

    def post(self, request):
        me = _me(request)
        if not svc.can_rate(me):
            return _bad("Only active employees can give ratings.", status.HTTP_403_FORBIDDEN)
        try:
            rating = svc.submit(me, request.data or {})
        except svc.RatingError as exc:
            return _bad(str(exc))
        return Response({"id": str(rating.id)}, status=status.HTTP_201_CREATED)


class MyRatingsView(APIView):
    """My own results: averages and comments, never who rated."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        me = _me(request)
        if me is None:
            return _bad("No staff profile.", status.HTTP_404_NOT_FOUND)
        rng = _range(request)
        if rng is None:
            return _bad("Invalid date range.")
        return Response(svc.results(me, start=rng[0], end=rng[1]))


class TraineesView(APIView):
    """Team leaders: the new hires they worked with during training."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        me = _me(request)
        return Response(
            {
                "trainees": [
                    {"id": str(u.id), "name": u.name, "hire_date": u.hire_date.isoformat()}
                    for u in svc.my_trainees(me)
                ]
            }
        )


class PersonRatingsView(APIView):
    """One person's results. Admins: everything (with raters, unless it's about them).
    Team leaders: trainee ratings of new hires they trained, without raters."""

    permission_classes = [HubStaffAccess]

    def get(self, request, user_id):
        try:
            ratee = HubUser.objects.get(id=uuid.UUID(str(user_id)))
        except (ValueError, HubUser.DoesNotExist):
            return _bad("Person not found.", status.HTTP_404_NOT_FOUND)
        rng = _range(request)
        if rng is None:
            return _bad("Invalid date range.")
        me = _me(request)
        if me is not None and me.id == ratee.id:
            return Response(svc.results(ratee, start=rng[0], end=rng[1]))
        if user_is_hub_admin(request.user):
            return Response(svc.results(ratee, start=rng[0], end=rng[1], show_raters=True))
        if me is not None and any(u.id == ratee.id for u in svc.my_trainees(me)):
            return Response(svc.results(ratee, start=rng[0], end=rng[1], kinds=["trainee"]))
        return _bad("You can't see this person's ratings.", status.HTTP_403_FORBIDDEN)


class RatingsOverviewView(APIView):
    """Admins: everyone rated in the range, with averages per category."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        if not user_is_hub_admin(request.user):
            return _bad("Admins only.", status.HTTP_403_FORBIDDEN)
        rng = _range(request)
        if rng is None:
            return _bad("Invalid date range.")
        return Response(
            {"from": rng[0].isoformat(), "to": rng[1].isoformat(), "people": svc.overview(start=rng[0], end=rng[1])}
        )


def _settings_body():
    svc.ensure_categories()
    cfg = svc.get_config()
    return {
        "manager_id": str(cfg.manager_id) if cfg.manager_id else None,
        "frequencies": svc.frequencies(cfg),
        "kinds": [{"id": k, "label": svc.KIND_LABELS[k]} for k in svc.KINDS],
        "categories": [
            {
                "id": str(c.id),
                "name": c.name,
                "description": c.description,
                "applies_to": c.applies_to or [],
                "active": c.active,
            }
            for c in HubRatingCategory.objects.all()
        ],
        "employees": [
            {"id": str(u.id), "name": u.name, "position": u.position or ""}
            for u in HubUser.objects.filter(status="active")
            .exclude(role__in=[HubUser.Role.DISPLAY, HubUser.Role.CONTRACTOR])
            .order_by("name")
        ],
    }


class RatingsSettingsView(APIView):
    """Admins: categories, how often each kind can be rated, and who the manager is."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        if not user_is_hub_admin(request.user):
            return _bad("Admins only.", status.HTTP_403_FORBIDDEN)
        return Response(_settings_body())

    def put(self, request):
        if not user_is_hub_admin(request.user):
            return _bad("Admins only.", status.HTTP_403_FORBIDDEN)
        data = request.data or {}
        freqs = data.get("frequencies") or {}
        cats = data.get("categories") or []
        if not isinstance(freqs, dict) or not isinstance(cats, list):
            return _bad("Invalid settings.")

        current = svc.frequencies(svc.get_config())
        clean_freqs = {}
        for kind in svc.KINDS:
            vals = freqs.get(kind, current[kind])  # a kind left out keeps its setting
            if not isinstance(vals, list) or any(v not in svc.PERIODS for v in vals):
                return _bad("Invalid frequency.")
            clean_freqs[kind] = [p for p in svc.PERIODS if p in vals]

        manager = None
        if data.get("manager_id"):
            try:
                manager = HubUser.objects.get(id=uuid.UUID(str(data["manager_id"])), status="active")
            except (ValueError, HubUser.DoesNotExist):
                return _bad("Manager not found.")

        clean_cats = []
        for c in cats:
            if not isinstance(c, dict):
                return _bad("Invalid category.")
            name = str(c.get("name") or "").strip()[:80]
            applies = c.get("applies_to") or []
            if not name:
                return _bad("Every category needs a name.")
            if not isinstance(applies, list) or any(k not in svc.KINDS for k in applies):
                return _bad(f"Invalid 'applies to' for {name}.")
            desc = str(c.get("description") or "").strip()[:500]
            clean_cats.append((c.get("id"), name, desc, list(dict.fromkeys(applies)), bool(c.get("active", True))))

        svc.ensure_categories()
        with transaction.atomic():
            cfg = svc.get_config()
            cfg.frequencies = clean_freqs
            cfg.manager = manager
            cfg.save()
            existing = {str(c.id): c for c in HubRatingCategory.objects.select_for_update()}
            for i, (cid, name, desc, applies, active) in enumerate(clean_cats):
                cat = existing.get(str(cid)) if cid else None
                if cat is None:
                    cat = HubRatingCategory(name=name)
                cat.name, cat.description, cat.applies_to, cat.active, cat.sort_order = name, desc, applies, active, i
                cat.save()
        return Response(_settings_body())
