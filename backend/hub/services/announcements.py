"""Announcements: Peter (and admins he allows) message chosen staff by email,
text and/or the bell, and every send is kept as a record.

Who gets it: active employees/contractors matching the chosen roles, narrowed
by area (sectors) and position when those are picked, plus anyone picked by name.
"""

from __future__ import annotations

import html
import logging
import threading
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from hub.models import HubAnnouncement, HubAnnouncementRecipient, HubUser
from hub.services import ghl
from hub.services.notify import event_key_for, notify_user
from hub.services.notify_email import public_link

logger = logging.getLogger(__name__)

TYPE_ANNOUNCEMENT = "announcement"
GROUP_ROLES = (HubUser.Role.EMPLOYEE, HubUser.Role.CONTRACTOR)
TITLE_MAX = 150
MESSAGE_MAX = 2000
DUPLICATE_WINDOW = timedelta(minutes=2)
STUCK_AFTER = timedelta(minutes=10)
SMS_MAX = 1400  # GHL refuses very long texts; the full message is in the Hub.
Delivery = HubAnnouncementRecipient.Delivery


class AnnounceError(Exception):
    pass


def _clean_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for v in value:
        s = str(v or "").strip()
        if s and s not in out:
            out.append(s)
    return out


def clean_audience(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    roles = [r for r in _clean_list(raw.get("roles")) if r in GROUP_ROLES]
    return {
        "roles": roles,
        "areas": _clean_list(raw.get("areas")),
        "positions": _clean_list(raw.get("positions")),
        "user_ids": _clean_list(raw.get("user_ids")),
    }


def _active():
    return HubUser.objects.filter(status=HubUser.Status.ACTIVE).exclude(role=HubUser.Role.DISPLAY)


def options() -> dict:
    people = list(_active().order_by("name"))
    staff = [u for u in people if u.role in GROUP_ROLES]
    areas = sorted({s.strip() for u in staff for s in (u.sectors or []) if str(s).strip()})
    positions = sorted({u.position.strip() for u in staff if (u.position or "").strip()})
    return {
        "areas": areas,
        "positions": positions,
        "people": [
            {
                "id": str(u.id),
                "name": u.name,
                "role": u.role,
                "position": u.position or "",
                "areas": [s for s in (u.sectors or []) if str(s).strip()],
                "has_email": bool((u.email or "").strip()),
                "has_phone": bool((u.phone or "").strip() or (u.ghl_id or "").strip()),
            }
            for u in people
        ],
        "email_from": settings.GHL_ANNOUNCE_EMAIL_FROM,
    }


def resolve(audience: dict) -> list[HubUser]:
    """Everyone the audience covers, each once, sorted by name."""
    aud = clean_audience(audience)
    chosen: dict[str, HubUser] = {}
    if aud["roles"]:
        areas = {a.lower() for a in aud["areas"]}
        positions = {p.lower() for p in aud["positions"]}
        for u in _active().filter(role__in=aud["roles"]):
            if areas and not areas & {str(s).strip().lower() for s in (u.sectors or [])}:
                continue
            if positions and (u.position or "").strip().lower() not in positions:
                continue
            chosen[str(u.id)] = u
    if aud["user_ids"]:
        valid = []
        for uid in aud["user_ids"]:
            try:
                valid.append(str(uuid.UUID(uid)))
            except ValueError:
                continue
        for u in _active().filter(id__in=valid):
            chosen[str(u.id)] = u
    return sorted(chosen.values(), key=lambda u: (u.name or "").lower())


def preview(audience: dict) -> dict:
    people = resolve(audience)
    return {
        "count": len(people),
        "no_email": sum(1 for u in people if not (u.email or "").strip()),
        "no_phone": sum(1 for u in people if not ((u.phone or "").strip() or (u.ghl_id or "").strip())),
        "people": [{"id": str(u.id), "name": u.name} for u in people],
    }


def create(actor: HubUser | None, data: dict) -> HubAnnouncement:
    title = str(data.get("title") or "").strip()
    message = str(data.get("message") or "").strip()
    send_email = bool(data.get("send_email"))
    send_sms = bool(data.get("send_sms"))
    if not title:
        raise AnnounceError("Add a title.")
    if len(title) > TITLE_MAX:
        raise AnnounceError(f"The title can be at most {TITLE_MAX} characters.")
    if not message:
        raise AnnounceError("Write a message.")
    if len(message) > MESSAGE_MAX:
        raise AnnounceError(f"The message can be at most {MESSAGE_MAX} characters.")
    audience = clean_audience(data.get("audience"))
    people = resolve(audience)
    if not people:
        raise AnnounceError("Nobody matches who you picked.")
    with transaction.atomic():
        if actor is not None:
            # A double click or a second tab must not send it twice.
            HubUser.objects.select_for_update().filter(pk=actor.pk).first()
            recent = HubAnnouncement.objects.filter(
                sent_by=actor,
                title=title,
                message=message,
                created_at__gte=timezone.now() - DUPLICATE_WINDOW,
            )
            if recent.exists():
                raise AnnounceError("This announcement was just sent.")
        ann = HubAnnouncement.objects.create(
            title=title,
            message=message,
            send_email=send_email,
            send_sms=send_sms,
            audience=audience,
            sent_by=actor,
            sent_by_name=(actor.name if actor else "") or "",
        )
        HubAnnouncementRecipient.objects.bulk_create(
            [
                HubAnnouncementRecipient(
                    announcement=ann,
                    user=u,
                    name=u.name or "",
                    email=(u.email or "").strip(),
                    phone=(u.phone or "").strip(),
                    email_status=Delivery.PENDING if send_email else Delivery.NONE,
                    sms_status=Delivery.PENDING if send_sms else Delivery.NONE,
                )
                for u in people
            ]
        )
        transaction.on_commit(lambda: start_dispatch(ann.id))
    return ann


def start_dispatch(ann_id, *, retry: bool = False) -> None:
    if getattr(settings, "HUB_ANNOUNCE_INLINE", False):
        dispatch(ann_id, retry=retry)
        return
    threading.Thread(target=_dispatch_in_thread, args=(ann_id, retry), daemon=True).start()


def _dispatch_in_thread(ann_id, retry: bool) -> None:
    close_old_connections()
    try:
        dispatch(ann_id, retry=retry)
    except Exception:
        logger.exception("Announcement %s sending crashed", ann_id)
        HubAnnouncement.objects.filter(id=ann_id).update(
            status=HubAnnouncement.Status.DONE, finished_at=timezone.now()
        )
    finally:
        close_old_connections()


def link_for(ann: HubAnnouncement) -> str:
    return f"/admin/announcements?id={ann.id}"


def _email_html(ann: HubAnnouncement, name: str) -> str:
    body = html.escape(ann.message).replace("\n", "<br>")
    first = html.escape((name or "").split(" ")[0] or "there")
    url = html.escape(public_link(link_for(ann)))
    return (
        '<div style="font-family:Arial,sans-serif;font-size:15px;color:#1f2937;line-height:1.5">'
        f"<p>Hi {first},</p>"
        f'<h2 style="font-size:18px;margin:16px 0 8px">{html.escape(ann.title)}</h2>'
        f"<p>{body}</p>"
        f'<p style="margin-top:20px"><a href="{url}">Open in the Hub</a></p>'
        f"<p>Clean on the Go</p></div>"
    )


def _sms_text(ann: HubAnnouncement) -> str:
    link = public_link(link_for(ann))
    message = ann.message
    room = SMS_MAX - len(ann.title) - len(link) - 40
    if len(message) > room:
        message = message[: max(room, 0)].rstrip() + "… (full message in the Hub)"
    return f"{ann.title}\n\n{message}\n\n{link}".strip()


def is_stuck(ann: HubAnnouncement) -> bool:
    """Still 'sending' but nothing has happened for a while (e.g. a server restart)."""
    if ann.status != HubAnnouncement.Status.SENDING:
        return False
    last = ann.touched_at or ann.created_at
    return last < timezone.now() - STUCK_AFTER


def dispatch(ann_id, *, retry: bool = False) -> None:
    """Send the bell, email and text to each pending recipient, saving each result."""
    ann = HubAnnouncement.objects.filter(id=ann_id).first()
    if ann is None:
        return
    wanted = [Delivery.PENDING, Delivery.FAILED] if retry else [Delivery.PENDING]
    recipients = ann.recipients.select_related("user")
    for r in recipients:
        user = r.user
        if user is None:
            continue
        HubAnnouncement.objects.filter(id=ann.id).update(touched_at=timezone.now())
        # The bell is deduped by event_key, so a resend never adds a second one.
        notify_user(
            user,
            type=TYPE_ANNOUNCEMENT,
            title=ann.title,
            body=ann.message[:300],
            link=link_for(ann),
            payload={"announcement_id": str(ann.id)},
            event_key=event_key_for(TYPE_ANNOUNCEMENT, ann.id, user.id),
        )
        changed = []
        if r.email_status in wanted:
            r.email_status = _send_email(ann, r, user)
            changed.append("email_status")
        if r.sms_status in wanted:
            r.sms_status = _send_sms(ann, r, user)
            changed.append("sms_status")
        if changed:
            r.save(update_fields=changed)
    HubAnnouncement.objects.filter(id=ann.id).update(
        status=HubAnnouncement.Status.DONE, finished_at=timezone.now()
    )


def _send_email(ann, r, user) -> str:
    to = (user.email or "").strip()
    if not to:
        return Delivery.MISSING
    try:
        ok = ghl.send_conversation_email(
            email=to,
            subject=ann.title,
            html=_email_html(ann, user.name),
            message=f"{ann.title}\n\n{ann.message}",
            name=user.name or "",
            email_from=settings.GHL_ANNOUNCE_EMAIL_FROM,
        )
    except Exception:
        logger.exception("Announcement email crashed for %s", user.id)
        ok = False
    return Delivery.SENT if ok else Delivery.FAILED


def _send_sms(ann, r, user) -> str:
    if not ((user.phone or "").strip() or (user.ghl_id or "").strip()):
        return Delivery.MISSING
    try:
        ok = ghl.send_conversation_sms(user, _sms_text(ann))
    except Exception:
        logger.exception("Announcement SMS crashed for %s", user.id)
        ok = False
    return Delivery.SENT if ok else Delivery.FAILED


def retry_failed(ann: HubAnnouncement) -> int:
    """Send again to anyone whose email or text failed. Returns how many people."""
    if ann.status == HubAnnouncement.Status.SENDING and not is_stuck(ann):
        raise AnnounceError("It's still sending. Try again in a minute.")
    # Pending too: a restart mid-send can leave some never tried.
    unsent = [Delivery.FAILED, Delivery.PENDING]
    count = ann.recipients.filter(Q(email_status__in=unsent) | Q(sms_status__in=unsent)).count()
    if not count:
        raise AnnounceError("Nothing failed, so there's nothing to resend.")
    # Claim it in one step, so two clicks (or two admins) can't both resend.
    cutoff = timezone.now() - STUCK_AFTER
    claimable = (
        Q(status=HubAnnouncement.Status.DONE)
        | Q(touched_at__lt=cutoff)
        | Q(touched_at__isnull=True, created_at__lt=cutoff)
    )
    claimed = (
        HubAnnouncement.objects.filter(id=ann.id)
        .filter(claimable)
        .update(status=HubAnnouncement.Status.SENDING, touched_at=timezone.now())
    )
    if not claimed:
        raise AnnounceError("It's already resending. Try again in a minute.")
    start_dispatch(ann.id, retry=True)
    return count


def _counts(ann: HubAnnouncement) -> dict:
    rs = list(ann.recipients.all())

    def tally(field):
        out = {"sent": 0, "failed": 0, "missing": 0, "pending": 0}
        for r in rs:
            v = getattr(r, field)
            if v in out:
                out[v] += 1
        return out

    return {"people": len(rs), "email": tally("email_status"), "sms": tally("sms_status")}


def summary(ann: HubAnnouncement) -> dict:
    return {
        "id": str(ann.id),
        "title": ann.title,
        "message": ann.message,
        "send_email": ann.send_email,
        "send_sms": ann.send_sms,
        "audience": ann.audience,
        "sent_by": ann.sent_by_name,
        "created_at": ann.created_at.isoformat(),
        "status": ann.status,
        "stuck": is_stuck(ann),
        "counts": _counts(ann),
    }


def detail(ann: HubAnnouncement) -> dict:
    data = summary(ann)
    data["recipients"] = [
        {
            "name": r.name,
            "email": r.email,
            "phone": r.phone,
            "email_status": r.email_status,
            "sms_status": r.sms_status,
        }
        for r in ann.recipients.all()
    ]
    return data


def received(ann: HubAnnouncement) -> dict:
    """What a recipient sees: no list of who else got it."""
    return {
        "id": str(ann.id),
        "title": ann.title,
        "message": ann.message,
        "sent_by": ann.sent_by_name,
        "created_at": ann.created_at.isoformat(),
    }
