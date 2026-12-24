from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from hub.models import HubAnnouncement, HubNotification, HubUser
from hub.services.auth import tokens_for_hub_user


def _client(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for_hub_user(user)['access']}")
    return c


@override_settings(HUB_ANNOUNCE_INLINE=True, GHL_ANNOUNCE_EMAIL_FROM="info@test.local")
class AnnouncementTests(TestCase):
    def setUp(self):
        mk = HubUser.objects.create
        A, E, C = HubUser.Role.ADMIN, HubUser.Role.EMPLOYEE, HubUser.Role.CONTRACTOR
        self.peter = mk(name="Peter", email="peter@t.local", role=A, can_send_announcements=True)
        self.cassidy = mk(name="Cassidy", email="cass@t.local", role=A)
        self.lead = mk(name="Lena Lead", email="lena@t.local", phone="+1555001", role=E,
                       position="Team Leader", sectors=["West-Island"])
        self.tech = mk(name="Tom Tech", email="", phone="+1555002", role=E,
                       position="Cleaning Technician", sectors=["West-Island", "Laval"])
        self.tech2 = mk(name="Vic Tech", email="vic@t.local", phone="", role=E,
                        position="Cleaning Technician", sectors=["Vaudreuil-Soulanges"])
        self.sub = mk(name="Sam Sub", email="sam@t.local", phone="+1555004", role=C,
                      position="Sub Contractor", sectors=["West-Island"])
        self.gone = mk(name="Old Staff", email="old@t.local", role=E, status=HubUser.Status.INACTIVE,
                       sectors=["West-Island"])
        self.tv = mk(name="TV", role=HubUser.Role.DISPLAY)

    def _names(self, audience):
        r = _client(self.peter).post("/api/announcements/preview/", {"audience": audience}, format="json")
        self.assertEqual(r.status_code, 200)
        return [p["name"] for p in r.data["people"]]

    def test_audience_rules(self):
        everyone = {"roles": ["employee", "contractor"]}
        self.assertEqual(self._names(everyone), ["Lena Lead", "Sam Sub", "Tom Tech", "Vic Tech"])
        self.assertEqual(self._names({"roles": ["employee"], "areas": ["West-Island"]}), ["Lena Lead", "Tom Tech"])
        # Area AND position narrow together.
        self.assertEqual(
            self._names({"roles": ["employee"], "areas": ["west-island"], "positions": ["Cleaning Technician"]}),
            ["Tom Tech"],
        )
        self.assertEqual(self._names({"roles": ["contractor"]}), ["Sam Sub"])
        # Picked by name, admins included; inactive, TV and junk ids ignored.
        self.assertEqual(
            self._names({"user_ids": [str(self.cassidy.id), str(self.gone.id), str(self.tv.id), "nope"]}),
            ["Cassidy"],
        )
        self.assertEqual(self._names({"roles": ["admin"]}), [])

    @patch("hub.services.announcements.ghl.send_conversation_sms", return_value=True)
    @patch("hub.services.announcements.ghl.send_conversation_email", return_value=True)
    def test_send_records_and_delivers(self, mock_email, mock_sms):
        c = _client(self.peter)
        body = {
            "title": "Holiday hours",
            "message": "Office closed Dec 25.\nMerry Christmas!",
            "send_email": True,
            "send_sms": True,
            "audience": {"roles": ["employee"], "areas": ["West-Island"], "user_ids": [str(self.tech2.id)]},
        }
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post("/api/announcements/", body, format="json")
        self.assertEqual(r.status_code, 201)
        ann = HubAnnouncement.objects.get()
        self.assertEqual(ann.status, "done")
        self.assertEqual(ann.sent_by_name, "Peter")
        rows = {x.name: (x.email_status, x.sms_status) for x in ann.recipients.all()}
        self.assertEqual(rows, {
            "Lena Lead": ("sent", "sent"),
            "Tom Tech": ("missing", "sent"),
            "Vic Tech": ("sent", "missing"),
        })
        self.assertEqual(sorted(k.kwargs["email"] for k in mock_email.call_args_list), ["lena@t.local", "vic@t.local"])
        self.assertEqual(mock_email.call_args.kwargs["email_from"], "info@test.local")
        self.assertIn("Merry Christmas!", mock_email.call_args.kwargs["html"])
        self.assertEqual(mock_sms.call_count, 2)
        self.assertIn("Office closed Dec 25.", mock_sms.call_args.args[1])
        self.assertEqual(HubNotification.objects.filter(type="announcement").count(), 3)

        # Same thing again right away: refused, not sent twice.
        with self.captureOnCommitCallbacks(execute=True):
            again = c.post("/api/announcements/", body, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(HubAnnouncement.objects.count(), 1)

        # Record: senders see counts; recipients see only their own, without the list.
        hist = c.get("/api/announcements/").data
        self.assertTrue(hist["can_send"])
        self.assertEqual(hist["items"][0]["counts"]["email"], {"sent": 2, "failed": 0, "missing": 1, "pending": 0})
        tom = _client(self.tech).get("/api/announcements/").data
        self.assertFalse(tom["can_send"])
        self.assertEqual([i["title"] for i in tom["items"]], ["Holiday hours"])
        self.assertNotIn("recipients", _client(self.tech).get(f"/api/announcements/{ann.id}/").data)
        self.assertEqual(_client(self.sub).get("/api/announcements/").data["items"], [])
        self.assertEqual(_client(self.sub).get(f"/api/announcements/{ann.id}/").status_code, 404)

    @patch("hub.services.announcements.ghl.send_conversation_sms", return_value=True)
    def test_retry_only_failed(self, mock_sms):
        c = _client(self.peter)
        with patch("hub.services.announcements.ghl.send_conversation_email", side_effect=[False, True]):
            with self.captureOnCommitCallbacks(execute=True):
                c.post("/api/announcements/", {
                    "title": "Hi", "message": "Test", "send_email": True,
                    "audience": {"user_ids": [str(self.lead.id), str(self.sub.id)]},
                }, format="json")
        ann = HubAnnouncement.objects.get()
        self.assertEqual(sorted(x.email_status for x in ann.recipients.all()), ["failed", "sent"])
        with patch("hub.services.announcements.ghl.send_conversation_email", return_value=True) as again:
            r = c.post(f"/api/announcements/{ann.id}/retry/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["retried"], 1)
        again.assert_called_once()
        mock_sms.assert_not_called()  # text wasn't chosen
        self.assertEqual(HubNotification.objects.filter(type="announcement").count(), 2)  # no extra bells
        self.assertEqual(c.post(f"/api/announcements/{ann.id}/retry/").status_code, 400)

    def test_permissions_and_validation(self):
        body = {"title": "X", "message": "Y", "audience": {"roles": ["employee"]}}
        self.assertEqual(_client(self.cassidy).post("/api/announcements/", body, format="json").status_code, 403)
        self.assertEqual(_client(self.cassidy).get("/api/announcements/options/").status_code, 403)
        self.assertEqual(_client(self.lead).post("/api/announcements/preview/", {}, format="json").status_code, 403)
        self.assertEqual(APIClient().get("/api/announcements/").status_code, 401)
        p = _client(self.peter)
        for bad in ({**body, "title": ""}, {**body, "message": " "}, {**body, "title": "x" * 151},
                    {**body, "audience": {"roles": ["admin"]}}):
            self.assertEqual(p.post("/api/announcements/", bad, format="json").status_code, 400)
        opts = p.get("/api/announcements/options/").data
        self.assertEqual(opts["areas"], ["Laval", "Vaudreuil-Soulanges", "West-Island"])
        self.assertEqual(opts["positions"], ["Cleaning Technician", "Sub Contractor", "Team Leader"])
        self.assertNotIn("Old Staff", [x["name"] for x in opts["people"]])

    def test_only_senders_can_grant_the_switch(self):
        r = _client(self.cassidy).patch(f"/api/users/{self.cassidy.id}/", {"canSendAnnouncements": True}, format="json")
        self.assertEqual(r.status_code, 400)
        r = _client(self.peter).patch(f"/api/users/{self.cassidy.id}/", {"canSendAnnouncements": True}, format="json")
        self.assertEqual(r.status_code, 200)
        self.cassidy.refresh_from_db()
        self.assertTrue(self.cassidy.can_send_announcements)
        self.assertTrue(_client(self.cassidy).get("/api/auth/me/").data["canSendAnnouncements"])
        # Staff don't see the switch on others.
        rows = _client(self.lead).get("/api/users/").data
        self.assertNotIn("canSendAnnouncements", next(u for u in rows if u["name"] == "Peter"))

    @patch("hub.services.announcements.ghl.send_conversation_sms", return_value=True)
    def test_stuck_send_can_be_resent_and_long_texts_are_cut(self, mock_sms):
        from datetime import timedelta

        from django.utils import timezone

        from hub.services import announcements as svc

        ann = HubAnnouncement.objects.create(
            title="Long", message="x" * 2000, send_sms=True, sent_by=self.peter, status="sending"
        )
        ann.recipients.create(user=self.lead, name=self.lead.name, sms_status="pending")
        c = _client(self.peter)
        self.assertEqual(c.post(f"/api/announcements/{ann.id}/retry/").status_code, 400)  # still sending
        HubAnnouncement.objects.filter(id=ann.id).update(touched_at=timezone.now() - timedelta(minutes=11))
        self.assertTrue(c.get(f"/api/announcements/{ann.id}/").data["stuck"])
        r = c.post(f"/api/announcements/{ann.id}/retry/")
        self.assertEqual(r.status_code, 200)
        text = mock_sms.call_args.args[1]
        self.assertLessEqual(len(text), svc.SMS_MAX)
        self.assertIn("full message in the Hub", text)
        self.assertEqual(r.data["recipients"][0]["sms_status"], "sent")
        self.assertEqual(HubNotification.objects.filter(type="announcement").count(), 1)

    def test_non_sender_admin_can_still_edit_a_sender(self):
        r = _client(self.cassidy).patch(f"/api/users/{self.peter.id}/", {"phone": "+1555999"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.peter.refresh_from_db()
        self.assertTrue(self.peter.can_send_announcements)

    def test_resend_is_claimed_once(self):
        from hub.services import announcements as svc

        ann = HubAnnouncement.objects.create(title="T", message="M", send_email=True, status="done")
        ann.recipients.create(user=self.lead, name="Lena Lead", email_status="failed")
        with patch.object(svc, "start_dispatch") as start:
            self.assertEqual(svc.retry_failed(ann), 1)
            # A second click on the same (now stale) copy is refused, not resent.
            with self.assertRaises(svc.AnnounceError):
                svc.retry_failed(ann)
        start.assert_called_once()

    def test_last_sender_cannot_be_switched_off(self):
        r = _client(self.peter).patch(f"/api/users/{self.peter.id}/", {"canSendAnnouncements": False}, format="json")
        self.assertEqual(r.status_code, 400)
        self.cassidy.can_send_announcements = True
        self.cassidy.save()
        r = _client(self.peter).patch(f"/api/users/{self.peter.id}/", {"canSendAnnouncements": False}, format="json")
        self.assertEqual(r.status_code, 200)
