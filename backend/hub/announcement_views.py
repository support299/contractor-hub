"""Announcements API. Senders (admins Peter allows) compose, preview, send and see
the full record; everyone else only sees the announcements sent to them."""

from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import HubAnnouncement
from .permissions import CanSendAnnouncements, HubStaffAccess, user_can_send_announcements
from .services import announcements as svc


def _bad(msg: str, code=status.HTTP_400_BAD_REQUEST) -> Response:
    return Response({"detail": msg}, status=code)


def _me(request):
    return getattr(request.user, "hub_profile", None)


class AnnouncementsView(APIView):
    """GET: senders get the full record, others what was sent to them. POST: send one."""

    permission_classes = [HubStaffAccess]

    def get(self, request):
        if user_can_send_announcements(request.user):
            items = HubAnnouncement.objects.prefetch_related("recipients")[:200]
            return Response({"can_send": True, "items": [svc.summary(a) for a in items]})
        me = _me(request)
        if me is None:
            return Response({"can_send": False, "items": []})
        items = HubAnnouncement.objects.filter(recipients__user=me).distinct()[:200]
        return Response({"can_send": False, "items": [svc.received(a) for a in items]})

    def post(self, request):
        if not user_can_send_announcements(request.user):
            return _bad("Only admins allowed to send announcements can do this.", status.HTTP_403_FORBIDDEN)
        try:
            ann = svc.create(_me(request), request.data or {})
        except svc.AnnounceError as e:
            return _bad(str(e))
        ann.refresh_from_db()
        return Response(svc.detail(ann), status=status.HTTP_201_CREATED)


class AnnouncementOptionsView(APIView):
    permission_classes = [CanSendAnnouncements]

    def get(self, request):
        return Response(svc.options())


class AnnouncementPreviewView(APIView):
    permission_classes = [CanSendAnnouncements]

    def post(self, request):
        return Response(svc.preview((request.data or {}).get("audience")))


class AnnouncementDetailView(APIView):
    permission_classes = [HubStaffAccess]

    def get(self, request, ann_id):
        ann = HubAnnouncement.objects.filter(id=ann_id).first() if _is_uuid(ann_id) else None
        if ann is None:
            return _bad("Announcement not found.", status.HTTP_404_NOT_FOUND)
        if user_can_send_announcements(request.user):
            return Response(svc.detail(ann))
        me = _me(request)
        if me is None or not ann.recipients.filter(user=me).exists():
            return _bad("Announcement not found.", status.HTTP_404_NOT_FOUND)
        return Response(svc.received(ann))


class AnnouncementRetryView(APIView):
    permission_classes = [CanSendAnnouncements]

    def post(self, request, ann_id):
        ann = HubAnnouncement.objects.filter(id=ann_id).first() if _is_uuid(ann_id) else None
        if ann is None:
            return _bad("Announcement not found.", status.HTTP_404_NOT_FOUND)
        try:
            count = svc.retry_failed(ann)
        except svc.AnnounceError as e:
            return _bad(str(e))
        ann.refresh_from_db()
        return Response({"retried": count, **svc.detail(ann)})


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False
