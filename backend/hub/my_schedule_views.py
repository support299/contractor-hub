"""GET /api/my-schedule/ : a contractor's visits for this week and the next 4, with the
estimated pay for each. Admins pass ?contractor=<id> to see what a contractor sees."""

import uuid

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import HubUser
from .permissions import HubAccess, user_is_hub_admin
from .services.my_schedule import schedule_for


class MyScheduleView(APIView):
    permission_classes = [HubAccess]

    def get(self, request):
        admin = user_is_hub_admin(request.user)
        me = getattr(request.user, "hub_profile", None)
        wanted = (request.query_params.get("contractor") or "").strip()

        if admin:
            contractors = HubUser.objects.filter(
                role=HubUser.Role.CONTRACTOR, status="active"
            ).order_by("name")
            body = {"contractors": [{"id": str(c.id), "name": c.name} for c in contractors]}
            target = None
            if wanted:
                try:
                    target = HubUser.objects.filter(
                        id=uuid.UUID(wanted), role=HubUser.Role.CONTRACTOR
                    ).first()
                except ValueError:
                    target = None
                if target is None:
                    return Response({"detail": "Contractor not found."}, status=status.HTTP_404_NOT_FOUND)
            elif me is not None and me.role == HubUser.Role.CONTRACTOR:
                target = me
            body["schedule"] = schedule_for(target) if target else None
            return Response(body)

        if me is None or me.role != HubUser.Role.CONTRACTOR:
            return Response(
                {"detail": "The schedule is for contractors."}, status=status.HTTP_403_FORBIDDEN
            )
        # Contractors only ever see their own schedule; ?contractor= is ignored.
        return Response({"contractors": [], "schedule": schedule_for(me)})
