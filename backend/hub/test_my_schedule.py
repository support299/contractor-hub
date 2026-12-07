from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from hub.models import HubPayOverride, HubPayVisit, HubUser, HubWorkHours
from hub.services.auth import tokens_for_hub_user

TODAY = date(2026, 11, 3)  # Tuesday; schedule runs to Sat Dec 5 (this week + 4)
WEEK = date(2026, 10, 18)


def _client(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for_hub_user(user)['access']}")
    return c


def _visit(vid, people, day, extra=(), **over):
    fields = {
        "status": "UPCOMING",
        "client_jobber_id": "C-1",
        "client_name": "Client One",
        "visit_amount": Decimal("200"),
        "discount_share": Decimal("0"),
        "tip_share": Decimal("0"),
        "amount_rule": "estimate",
        "amount_is_estimate": True,
        **over,
    }
    v = HubPayVisit.objects.create(
        jobber_visit_id=vid,
        visit_date=day,
        assigned_user_ids=[p.jobber_id for p in people] + list(extra),
        **fields,
    )
    v.assignees.set(people)
    return v


@patch("hub.services.contractor_pay.toronto_today", return_value=TODAY)
class MyScheduleTests(TestCase):
    def setUp(self):
        self.cara = HubUser.objects.create(
            name="Cara", role=HubUser.Role.CONTRACTOR, jobber_id="J-CARA", contractor_percent=Decimal("30")
        )
        self.dan = HubUser.objects.create(name="Dan", role=HubUser.Role.CONTRACTOR, jobber_id="J-DAN")
        self.emp = HubUser.objects.create(name="Emp", role=HubUser.Role.EMPLOYEE, jobber_id="J-EMP")
        self.peter = HubUser.objects.create(name="Peter", email="p@test.local", role=HubUser.Role.ADMIN)

    def test_contractor_sees_own_upcoming_visits_with_estimate(self, _today):
        _visit("V1", [self.cara, self.emp], date(2026, 11, 4), extra=["J-X"])  # 200 × 30% ÷ 3
        _visit("V2", [self.cara], date(2026, 11, 12), client_name="Later")
        _visit("PAST", [self.cara], date(2026, 11, 2))
        _visit("FAR", [self.cara], date(2026, 12, 6))  # after this week + 4
        _visit("GONE", [self.cara], date(2026, 11, 5), status="DELETED")
        _visit("DAN", [self.dan], date(2026, 11, 4))

        body = _client(self.cara).get("/api/my-schedule/").json()
        s = body["schedule"]
        self.assertEqual((s["from"], s["to"]), ("2026-11-03", "2026-12-05"))
        self.assertEqual([v["client_name"] for v in s["visits"]], ["Client One", "Later"])
        first = s["visits"][0]
        self.assertEqual((first["estimated_pay"], first["headcount"], first["team"]), ("20.00", 3, ["Cara", "Emp"]))
        self.assertEqual(
            s["weeks"],
            [
                {"week_start": "2026-11-01", "visits": 1, "estimated_pay": "20.00"},
                {"week_start": "2026-11-08", "visits": 1, "estimated_pay": "60.00"},
            ],
        )
        # A contractor can't look at someone else's schedule.
        other = _client(self.cara).get(f"/api/my-schedule/?contractor={self.dan.id}").json()
        self.assertEqual(other["schedule"]["contractor_name"], "Cara")
        self.assertEqual(other["contractors"], [])

    def test_no_percent_shows_no_estimate_and_override_wins(self, _today):
        _visit("V1", [self.dan], date(2026, 11, 4))
        v2 = _visit("V2", [self.dan], date(2026, 11, 5))
        HubPayOverride.objects.create(visit=v2, contractor=self.dan, amount=Decimal("45"), reason="Agreed")
        pays = [v["estimated_pay"] for v in _client(self.dan).get("/api/my-schedule/").json()["schedule"]["visits"]]
        self.assertEqual(pays, [None, "45.00"])

    def test_admin_picks_a_contractor_employee_is_refused(self, _today):
        _visit("V1", [self.cara], date(2026, 11, 4))
        body = _client(self.peter).get("/api/my-schedule/").json()
        self.assertIsNone(body["schedule"])
        self.assertEqual([c["name"] for c in body["contractors"]], ["Cara", "Dan"])
        body = _client(self.peter).get(f"/api/my-schedule/?contractor={self.cara.id}").json()
        self.assertEqual(body["schedule"]["visits"][0]["estimated_pay"], "60.00")
        self.assertEqual(_client(self.peter).get(f"/api/my-schedule/?contractor={self.emp.id}").status_code, 404)
        self.assertEqual(_client(self.emp).get("/api/my-schedule/").status_code, 403)


@patch("hub.services.contractor_pay.toronto_today", return_value=TODAY)
@patch("hub.services.ghl.send_conversation_email", return_value=True)
class HoursAndRateTests(TestCase):
    def setUp(self):
        self.cara = HubUser.objects.create(
            name="Cara", email="c@test.local", role=HubUser.Role.CONTRACTOR, jobber_id="J-CARA",
            contractor_percent=Decimal("30"), supplies_deduction=Decimal("10"),
        )
        self.peter = HubUser.objects.create(
            name="Peter", email="p@test.local", role=HubUser.Role.ADMIN, can_change_contractor_pay=True
        )
        _visit("V1", [self.cara], date(2026, 10, 20), status="COMPLETED", amount_rule="invoice",
               amount_is_estimate=False, tip_share=Decimal("12"))
        # 60 pay + 12 tip = 72 before the 10 supplies deduction.

    def _hours(self, *days):
        for day, reg, gen in days:
            HubWorkHours.objects.create(
                employee=self.cara, work_date=day, regular_hours=Decimal(reg), general_hours=Decimal(gen), source="jobber"
            )

    def test_totals_show_job_hours_and_rate_before_deductions(self, _send, _today):
        self._hours((date(2026, 10, 20), "3.5", "2"), (date(2026, 10, 22), "1", "0"), (date(2026, 10, 25), "8", "0"))
        c = _client(self.peter).get(f"/api/contractor-pay/?week={WEEK}").json()["summary"]["by_contractor"][0]
        self.assertEqual((c["total"], c["hours"], c["hourly_rate"]), ("62.00", "4.50", "16.00"))  # 72 ÷ 4.5

    def test_no_hours_no_rate(self, _send, _today):
        c = _client(self.peter).get(f"/api/contractor-pay/?week={WEEK}").json()["summary"]["by_contractor"][0]
        self.assertEqual((c["hours"], c["hourly_rate"]), ("0.00", None))
        _client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/")
        html = _client(self.peter).get(f"/api/contractor-pay/weeks/{WEEK}/emails/{self.cara.id}/").json()["html"]
        self.assertNotIn("Hours worked", html)

    def test_pay_email_has_hours_and_rate(self, _send, _today):
        self._hours((date(2026, 10, 20), "4", "0"))
        _client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/")
        html = _client(self.peter).get(f"/api/contractor-pay/weeks/{WEEK}/emails/{self.cara.id}/").json()["html"]
        self.assertIn("Hours worked: <strong>4</strong>", html)
        self.assertIn("$18.00/h", html)  # 72 ÷ 4
        self.assertIn("Total: $62.00", html)
