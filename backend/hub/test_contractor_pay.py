from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from hub.models import (
    HubClientPayRule,
    HubPayAdjustment,
    HubPayChangeLog,
    HubPayDeduction,
    HubPayOverride,
    HubPayVisit,
    HubUser,
)
from hub.services import contractor_pay as pay
from hub.services.auth import tokens_for_hub_user

TODAY = date(2026, 11, 3)
WEEK = date(2026, 10, 18)  # Sunday; the week runs to Sat 24 Oct


def _client(user: HubUser) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for_hub_user(user)['access']}")
    return c


@patch("hub.services.contractor_pay.toronto_today", return_value=TODAY)
class ContractorPayTests(TestCase):
    def setUp(self):
        self.cara = HubUser.objects.create(
            name="Cara",
            role=HubUser.Role.CONTRACTOR,
            jobber_id="J-CARA",
            contractor_percent=Decimal("30"),
            supplies_deduction=Decimal("10"),
        )
        self.dan = HubUser.objects.create(
            name="Dan", role=HubUser.Role.CONTRACTOR, jobber_id="J-DAN", contractor_percent=Decimal("25")
        )
        self.emp = HubUser.objects.create(name="Emp", role=HubUser.Role.EMPLOYEE, jobber_id="J-EMP")
        self.peter = HubUser.objects.create(
            name="Peter", email="peter@test.local", role=HubUser.Role.ADMIN, can_change_contractor_pay=True
        )
        self.office = HubUser.objects.create(name="Office", email="office@test.local", role=HubUser.Role.ADMIN)

    def _visit(self, vid, people, extra_ids=(), **over):
        fields = {
            "visit_date": date(2026, 10, 20),
            "status": "COMPLETED",
            "client_jobber_id": "C-1",
            "client_name": "Client One",
            "visit_amount": Decimal("200"),
            "discount_share": Decimal("0"),
            "tip_share": Decimal("0"),
            "amount_rule": "invoice",
            **over,
        }
        v = HubPayVisit.objects.create(
            jobber_visit_id=vid, assigned_user_ids=[p.jobber_id for p in people] + list(extra_ids), **fields
        )
        v.assignees.set(people)
        return v

    def _rows(self, **filters):
        rows = pay.build_rows(WEEK, date(2026, 10, 24))
        return [r for r in rows if all(r.get(k) == val for k, val in filters.items())]

    def test_percent_split_by_everyone_on_visit_and_tips_on_top(self, _today):
        # Peter's example: 1 contractor with 3 employees gets a quarter of their %.
        self._visit("V1", [self.cara, self.emp], extra_ids=["J-X", "J-Y"], tip_share=Decimal("20"))
        pay_row = self._rows(type="pay")[0]
        self.assertEqual(pay_row["amount_paid"], "15.00")  # 200 × 30% ÷ 4
        self.assertEqual(pay_row["pay_rule"], "percent")
        self.assertEqual(self._rows(type="tip")[0]["amount_paid"], "5.00")  # 20 ÷ 4
        # The page shows who is on the visit: 4 people, 2 of them not in the Hub.
        self.assertEqual((pay_row["headcount"], pay_row["team"]), (4, ["Cara", "Emp"]))

    def test_highest_percent_after_discount_split_between_contractors(self, _today):
        self._visit("V1", [self.cara, self.dan], discount_share=Decimal("20"))
        amounts = {r["contractor_name"]: r["amount_paid"] for r in self._rows(type="pay")}
        self.assertEqual(amounts, {"Cara": "27.00", "Dan": "27.00"})  # 180 × 30% ÷ 2

    def test_fixed_client_rule_and_review_flag_cleared(self, _today):
        HubClientPayRule.objects.create(client_jobber_id="C-1", rule="fixed", fixed_amount=Decimal("100"))
        self._visit("V1", [self.cara, self.emp], amount_needs_review=True)
        row = self._rows(type="pay")[0]
        self.assertEqual((row["amount_paid"], row["pay_rule"]), ("50.00", "fixed"))
        self.assertNotIn("amount_needs_review", row["flags"])

    def test_not_completed_is_void_and_internal_has_no_price(self, _today):
        self._visit("V1", [self.cara], status="LATE")
        self._visit("V2", [self.dan], internal=True, visit_amount=Decimal("0"))
        late = self._rows(jobber_visit_id="V1", type="pay")[0]
        self.assertEqual((late["status"], late["amount_paid"]), ("void", "0.00"))
        internal = self._rows(jobber_visit_id="V2", type="pay")[0]
        self.assertEqual(internal["amount_paid"], "0.00")
        self.assertIn("no_price", internal["flags"])

    def test_supplies_only_in_weeks_worked_plus_restock(self, _today):
        self._visit("V1", [self.cara])
        HubPayDeduction.objects.create(
            contractor=self.cara, amount=Decimal("12.50"), date=date(2026, 10, 21), note="Mops"
        )
        rows = self._rows(contractor_name="Cara")
        supplies = [r for r in rows if r["type"] == "supplies_deduction"]
        self.assertEqual([(r["amount_paid"], r["date"]) for r in supplies], [("-10.00", "2026-10-24")])
        self.assertEqual([r["amount_paid"] for r in rows if r["type"] == "restock_deduction"], ["-12.50"])
        self.assertEqual(pay.summarize(rows)["by_contractor"][0]["total"], "37.50")  # 60 - 10 - 12.50

    def test_clearing_supplies_deduction_on_user_removes_it(self, _today):
        self._visit("V1", [self.cara])
        self.assertTrue(self._rows(type="supplies_deduction"))
        r = _client(self.office).patch(f"/api/users/{self.cara.id}/", {"suppliesDeduction": None}, format="json")
        self.assertEqual(r.status_code, 200)
        self.cara.refresh_from_db()
        self.assertIsNone(self.cara.supplies_deduction)
        self.assertEqual(self._rows(type="supplies_deduction"), [])

    def test_car_rental_daily_weekly_and_other_deductions(self, _today):
        self._visit("V1", [self.cara])
        url = "/api/contractor-pay/restocks/"
        base = {"contractor_id": str(self.cara.id), "date": "2026-10-21"}
        c = _client(self.peter)
        r = c.post(url, {**base, "kind": "car_rental", "unit": "day", "quantity": 3, "rate": "45"}, format="json")
        self.assertEqual(r.status_code, 201)
        r = c.post(url, {**base, "kind": "car_rental", "unit": "week", "quantity": "1", "rate": "200", "note": "Van"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(c.post(url, {**base, "kind": "other", "amount": "5", "note": "Parking"}, format="json").status_code, 201)
        # Old clients send no kind: still a restock.
        self.assertEqual(c.post(url, {**base, "amount": "2", "note": "Mops"}, format="json").status_code, 201)

        rows = {(r["type"], r["amount_paid"], r["note"]) for r in self._rows(contractor_name="Cara") if r["type"].endswith("_deduction")}
        self.assertEqual(
            rows,
            {
                ("supplies_deduction", "-10.00", "Weekly supplies deduction"),
                ("car_rental_deduction", "-135.00", "3 days × $45.00"),
                ("car_rental_deduction", "-200.00", "1 week × $200.00 · Van"),
                ("other_deduction", "-5.00", "Parking"),
                ("restock_deduction", "-2.00", "Mops"),
            },
        )
        self.assertEqual(pay.summarize(self._rows(contractor_name="Cara"))["by_contractor"][0]["deductions"], "-352.00")

        # Shown by name in the pay email.
        self.assertEqual(c.post(f"/api/contractor-pay/weeks/{WEEK}/paid/").status_code, 200)
        self.cara.email = "cara@test.local"
        self.cara.save()
        html = c.get(f"/api/contractor-pay/weeks/{WEEK}/emails/{self.cara.id}/").json()["html"]
        for text in ("Car rental: 3 days × $45.00", "Car rental: 1 week × $200.00 · Van", "Deduction: Parking", "Restock: Mops", "-$135.00"):
            self.assertIn(text, html)

    def test_car_rental_needs_unit_quantity_and_rate(self, _today):
        url = "/api/contractor-pay/restocks/"
        base = {"contractor_id": str(self.cara.id), "date": "2026-10-21", "kind": "car_rental"}
        c = _client(self.peter)
        for body in (
            {"quantity": 2, "rate": "40"},
            {"unit": "day", "quantity": 0, "rate": "40"},
            {"unit": "day", "quantity": 40, "rate": "40"},
            {"unit": "week", "quantity": 1, "rate": "0"},
            {"unit": "day", "quantity": "two", "rate": "40"},
        ):
            self.assertEqual(c.post(url, {**base, **body}, format="json").status_code, 400, body)
        self.assertEqual(c.post(url, {**base, "kind": "other", "amount": "5"}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {**base, "kind": "boat", "amount": "5", "note": "x"}, format="json").status_code, 400)
        self.assertEqual(
            _client(self.office).post(url, {**base, "unit": "day", "quantity": 1, "rate": "40"}, format="json").status_code, 403
        )

    def test_override_needs_pay_permission_and_is_logged(self, _today):
        v = self._visit("V1", [self.cara])
        body = {"visit_id": str(v.id), "contractor_id": str(self.cara.id), "amount": "80", "reason": "Agreed rate"}
        self.assertEqual(_client(self.office).post("/api/contractor-pay/overrides/", body, format="json").status_code, 403)
        r = _client(self.peter).post("/api/contractor-pay/overrides/", body, format="json")
        self.assertEqual(r.status_code, 200)
        row = self._rows(type="pay")[0]
        self.assertEqual((row["amount_paid"], row["calculated_amount"]), ("80.00", "60.00"))
        self.assertEqual((row["pay_rule"], row["changed_by"]), ("override", "Peter"))
        self.assertTrue(HubPayChangeLog.objects.filter(action="override.set").exists())
        # Reading is fine for any admin.
        self.assertEqual(_client(self.office).get(f"/api/contractor-pay/?week={WEEK}").status_code, 200)

    def test_paid_week_is_frozen_and_only_increases_become_adjustments(self, _today):
        v = self._visit("V1", [self.cara])
        r = _client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/")
        self.assertEqual(r.status_code, 200)

        # Invoice drops (discount added later): left alone.
        v.discount_share = Decimal("50")
        v.save()
        self.assertEqual(pay.record_late_changes(), 0)
        self.assertEqual(self._rows(type="pay")[0]["amount_paid"], "60.00")

        # Tip arrives and the invoice ends up higher: both paid as adjustments.
        v.discount_share = Decimal("0")
        v.visit_amount = Decimal("300")
        v.tip_share = Decimal("15")
        v.save()
        self.assertEqual(pay.record_late_changes(), 2)
        self.assertEqual(pay.record_late_changes(), 0)  # not added twice
        amounts = sorted(HubPayAdjustment.objects.values_list("amount", flat=True))
        self.assertEqual(amounts, [Decimal("15.00"), Decimal("30.00")])
        self.assertTrue(all(a.date == TODAY for a in HubPayAdjustment.objects.all()))
        adj = [r for r in pay.build_rows(TODAY, TODAY) if r["type"] == "adjustment"]
        self.assertEqual(len(adj), 2)
        self.assertFalse(adj[0]["week_paid"])

        # The paid week can't be changed.
        body = {"visit_id": str(v.id), "contractor_id": str(self.cara.id), "amount": "1", "reason": "x"}
        self.assertEqual(_client(self.peter).post("/api/contractor-pay/overrides/", body, format="json").status_code, 400)
        self.assertEqual(_client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/").status_code, 400)

    def test_weeks_paid_before_people_column_still_show_people(self, _today):
        from hub.models import HubPayWeek

        self._visit("V1", [self.cara, self.dan], extra_ids=["J-X"])
        _client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/")
        # Simulate a week frozen before rows carried headcount/team.
        week = HubPayWeek.objects.get(week_start=WEEK)
        week.rows = [{k: v for k, v in r.items() if k not in ("headcount", "team")} for r in week.rows]
        week.save()
        row = self._rows(type="pay", contractor_name="Cara")[0]
        self.assertTrue(row["week_paid"])
        self.assertEqual((row["headcount"], row["team"]), (3, ["Cara", "Dan"]))

    def test_cannot_pay_week_while_a_contractor_has_no_percent(self, _today):
        self.dan.contractor_percent = None
        self.dan.save()
        v = self._visit("V1", [self.dan])
        r = _client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Dan", r.json()["detail"])
        # An override settles it.
        HubPayOverride.objects.create(visit=v, contractor=self.dan, amount=Decimal("40"), reason="Agreed")
        self.assertEqual(_client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/").status_code, 200)

    def test_cannot_pay_unfinished_week(self, _today):
        r = _client(self.peter).post("/api/contractor-pay/weeks/2026-11-01/paid/")
        self.assertEqual(r.status_code, 400)

    def test_percent_on_user_needs_pay_permission(self, _today):
        url = f"/api/users/{self.cara.id}/"
        self.assertEqual(
            _client(self.office).patch(url, {"contractorPercent": "40"}, format="json").status_code, 400
        )
        # Saving the same value (e.g. editing the name) is fine.
        self.assertEqual(
            _client(self.office).patch(url, {"name": "Cara B", "contractorPercent": "30.00"}, format="json").status_code,
            200,
        )
        self.assertEqual(_client(self.peter).patch(url, {"contractorPercent": "40"}, format="json").status_code, 200)
        self.cara.refresh_from_db()
        self.assertEqual(self.cara.contractor_percent, Decimal("40"))
        self.assertTrue(HubPayChangeLog.objects.filter(action="user.contractor_percent").exists())

    def test_export_section(self, _today):
        from hub.services.analytics_extra import build_contractor_pay_section

        self._visit("V1", [self.cara])
        section = build_contractor_pay_section(WEEK, date(2026, 10, 24))
        self.assertTrue(section["available"])
        ids = [r["id"] for r in section["records"]]
        self.assertIn(f"pay:V1:{self.cara.id}", ids)
        self.assertIn(f"ded:supplies:{self.cara.id}:2026-10-18", ids)
        self.assertNotIn("basis", section["records"][0])
        self.assertEqual(HubPayOverride.objects.count(), 0)


@patch("hub.services.contractor_pay.toronto_today", return_value=TODAY)
@patch("hub.services.ghl.send_conversation_email", return_value=True)
class PayEmailSendTests(TestCase):
    def setUp(self):
        self.cara = HubUser.objects.create(
            name="Cara Smith",
            email="cara@test.local",
            role=HubUser.Role.CONTRACTOR,
            jobber_id="J-CARA",
            contractor_percent=Decimal("30"),
            supplies_deduction=Decimal("10"),
        )
        self.dan = HubUser.objects.create(
            name="Dan", role=HubUser.Role.CONTRACTOR, jobber_id="J-DAN", contractor_percent=Decimal("25")
        )
        self.peter = HubUser.objects.create(
            name="Peter", email="peter@test.local", role=HubUser.Role.ADMIN, can_change_contractor_pay=True
        )
        self.office = HubUser.objects.create(name="Office", email="office@test.local", role=HubUser.Role.ADMIN)
        for vid, who, client, tip in (("V1", [self.cara], "Globe & Co", "20"), ("V2", [self.cara, self.dan], "Acme", "0")):
            v = HubPayVisit.objects.create(
                jobber_visit_id=vid,
                assigned_user_ids=[p.jobber_id for p in who],
                visit_date=date(2026, 10, 20),
                status="COMPLETED",
                client_jobber_id=f"C-{vid}",
                client_name=client,
                visit_amount=Decimal("200"),
                discount_share=Decimal("0"),
                tip_share=Decimal(tip),
                amount_rule="invoice",
            )
            v.assignees.set(who)
        HubPayDeduction.objects.create(
            contractor=self.cara, amount=Decimal("5"), date=date(2026, 10, 21), note="Mops"
        )
        self.url = f"/api/contractor-pay/weeks/{WEEK}/emails/"

    def _pay_week(self):
        self.assertEqual(_client(self.peter).post(f"/api/contractor-pay/weeks/{WEEK}/paid/").status_code, 200)

    def test_only_paid_weeks(self, _send, _today):
        r = _client(self.peter).get(self.url)
        self.assertEqual(r.status_code, 400)
        self.assertIn("paid", r.json()["detail"])

    def test_preview_lists_clients_deductions_and_total(self, _send, _today):
        self._pay_week()
        overview = _client(self.office).get(self.url).json()
        self.assertEqual(overview["from"], "payments@cleanonthego.com")
        cara = next(c for c in overview["contractors"] if c["contractor_name"] == "Cara Smith")
        # V1 60 + tip 20, V2 200×30%÷2 = 30, supplies -10, restock -5
        self.assertEqual((cara["total"], cara["email"], cara["sent_at"]), ("95.00", "cara@test.local", None))

        p = _client(self.office).get(f"{self.url}{self.cara.id}/").json()
        self.assertEqual(p["subject"], "Your pay for Oct 18 – Oct 24, 2026: $95.00")
        html = p["html"]
        for text in ("Hi Cara,", "Globe &amp; Co", "Acme", "$80.00", "$30.00", "Supplies", "Restock: Mops", "-$5.00", "-$10.00", "Total: $95.00"):
            self.assertIn(text, html)

    def test_send_records_and_needs_pay_permission(self, send, _today):
        self._pay_week()
        target = f"{self.url}{self.cara.id}/"
        self.assertEqual(_client(self.office).post(target, {}, format="json").status_code, 403)
        self.assertEqual(_client(self.peter).post(target, {}, format="json").status_code, 200)
        kwargs = send.call_args.kwargs
        self.assertEqual((kwargs["email"], kwargs["email_from"]), ("cara@test.local", "payments@cleanonthego.com"))
        cara = next(c for c in _client(self.peter).get(self.url).json()["contractors"] if c["contractor_name"] == "Cara Smith")
        self.assertIsNotNone(cara["sent_at"])
        self.assertEqual(cara["sent_by"], "Peter")
        self.assertTrue(HubPayChangeLog.objects.filter(action="pay_email.sent").exists())

    def test_test_send_goes_to_me_and_is_not_recorded(self, send, _today):
        from hub.models import HubPayEmail

        self._pay_week()
        r = _client(self.peter).post(f"{self.url}{self.cara.id}/", {"test": True}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(send.call_args.kwargs["email"], "peter@test.local")
        self.assertTrue(send.call_args.kwargs["subject"].startswith("[Test] "))
        self.assertEqual(HubPayEmail.objects.count(), 0)

    def test_no_email_or_ghl_failure(self, send, _today):
        self._pay_week()
        r = _client(self.peter).post(f"{self.url}{self.dan.id}/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("no email", r.json()["detail"])
        send.return_value = False
        r = _client(self.peter).post(f"{self.url}{self.cara.id}/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        cara = next(c for c in _client(self.peter).get(self.url).json()["contractors"] if c["contractor_name"] == "Cara Smith")
        self.assertTrue(cara["last_failed"])
        self.assertIsNone(cara["sent_at"])

    def test_void_visits_left_out_and_adjustments_listed(self, _send, _today):
        late = HubPayVisit.objects.create(
            jobber_visit_id="V3", assigned_user_ids=["J-CARA"], visit_date=date(2026, 10, 22),
            status="LATE", client_jobber_id="C-V3", client_name="Skipped Client",
            visit_amount=Decimal("500"), discount_share=Decimal("0"), tip_share=Decimal("0"), amount_rule="invoice",
        )
        late.assignees.set([self.cara])
        HubPayAdjustment.objects.create(
            source_row_id="x", contractor=self.cara, visit=HubPayVisit.objects.get(jobber_visit_id="V2"),
            amount=Decimal("7.50"), date=date(2026, 10, 23), note="Tip came in late",
        )
        self._pay_week()
        html = _client(self.peter).get(f"{self.url}{self.cara.id}/").json()["html"]
        self.assertNotIn("Skipped Client", html)
        self.assertIn("Adjustment: Acme (Tip came in late)", html)
        self.assertIn("Total: $102.50", html)


@patch("hub.services.contractor_pay.toronto_today", return_value=TODAY)
class ContractorEarningsTests(TestCase):
    """Dashboard earnings for contractors come from Contractor Pay, not payroll records."""

    setUp = ContractorPayTests.setUp
    _visit = ContractorPayTests._visit

    def test_earnings_match_pay_totals_and_stay_private(self, _today):
        self._visit("E1", [self.cara], tip_share=Decimal("15"))  # 60 + 15 tip - 10 supplies = 65
        self._visit("E2", [self.dan])  # 200 x 25% = 50
        url = "/api/contractor-pay/earnings/?from=2026-10-18&to=2026-10-24"

        admin = _client(self.office).get(url).json()
        self.assertEqual(admin["by_contractor"], {str(self.cara.id): "65.00", str(self.dan.id): "50.00"})
        self.assertEqual(admin["tips_by_contractor"], {str(self.cara.id): "15.00", str(self.dan.id): "0.00"})

        own = _client(self.cara).get(url).json()
        self.assertEqual(own["by_contractor"], {str(self.cara.id): "65.00"})  # never another contractor's pay
        self.assertEqual(own["tips_by_contractor"], {str(self.cara.id): "15.00"})

        self.assertEqual(_client(self.emp).get(url).json()["by_contractor"], {})
        # Outside the dates: nothing.
        self.assertEqual(
            _client(self.office).get("/api/contractor-pay/earnings/?from=2026-11-01&to=2026-11-07").json()["by_contractor"],
            {},
        )
        self.assertEqual(_client(self.office).get("/api/contractor-pay/earnings/?from=bad").status_code, 400)
        self.assertEqual(
            _client(self.office).get("/api/contractor-pay/earnings/?from=2026-10-24&to=2026-10-18").status_code, 400
        )
