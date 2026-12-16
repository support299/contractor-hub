from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from hub.models import HubPayVisit, HubRating, HubRatingCategory, HubUser
from hub.services.auth import tokens_for_hub_user

TODAY = date(2026, 12, 16)  # Wednesday; week started Sun Dec 13


def _client(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens_for_hub_user(user)['access']}")
    return c


def _visit(vid, people, day, **over):
    v = HubPayVisit.objects.create(
        jobber_visit_id=vid,
        visit_date=day,
        status=over.pop("status", "COMPLETED"),
        client_jobber_id="C-1",
        client_name="Client",
        visit_amount=Decimal("100"),
        discount_share=Decimal("0"),
        tip_share=Decimal("0"),
        assigned_user_ids=[p.jobber_id for p in people],
    )
    v.assignees.set(people)
    return v


def _emp(name, position="Cleaning Technician", **kw):
    return HubUser.objects.create(
        name=name, role=kw.pop("role", HubUser.Role.EMPLOYEE), position=position, jobber_id=f"J-{name}", **kw
    )


def _scores(item, value=4):
    return {c["id"]: value for c in item["categories"]}


@patch("hub.services.contractor_pay.toronto_today", return_value=TODAY)
class RatingsTests(TestCase):
    def setUp(self):
        self.cassidy = _emp("Cassidy", "Production Manager", role=HubUser.Role.ADMIN)
        self.peter = HubUser.objects.create(name="Peter", email="p@test.local", role=HubUser.Role.ADMIN)
        self.tl = _emp("Tina", "Team Leader")
        self.tl2 = _emp("Ted", "Team Leader")
        self.tech = _emp("Abby")
        self.newbie = _emp("Zoe", hire_date=date(2026, 12, 14))  # training Dec 14–23
        self.office = _emp("Lorena", "Marketing Manager")
        self.contractor = _emp("Cara", "Sub Contractor", role=HubUser.Role.CONTRACTOR)
        _visit("V1", [self.tl, self.tech, self.newbie, self.contractor], date(2026, 12, 15))
        _visit("V2", [self.tl2, self.tech], date(2026, 12, 20))  # future: not worked yet
        _visit("V3", [self.tl2, self.tech], date(2026, 12, 15), status="DELETED")

    def _todo(self, user):
        return _client(user).get("/api/ratings/").json()["todo"]

    def test_technician_rates_team_leader_worked_with_and_manager(self, _t):
        todo = self._todo(self.tech)
        current = {(i["ratee_name"], i["kind"]) for i in todo if i["current"]}
        self.assertEqual(current, {("Tina", "team_leader"), ("Cassidy", "manager")})
        tl_item = next(i for i in todo if i["kind"] == "team_leader")
        self.assertEqual([c["name"] for c in tl_item["categories"]][-1], "Resourcefulness")
        tech_cats = [c["name"] for c in next(i for i in self._todo(self.tl) if i["kind"] == "technician")["categories"]]
        self.assertNotIn("Resourcefulness", tech_cats)

    def test_team_leader_rates_technicians_and_new_hire_daily(self, _t):
        todo = self._todo(self.tl)
        kinds = {(i["ratee_name"], i["kind"], i["period"]) for i in todo if i["current"]}
        # Zoe is in training: rated as a new hire (daily), not as a weekly technician.
        self.assertIn(("Abby", "technician", "week"), kinds)
        self.assertNotIn(("Zoe", "technician", "week"), kinds)
        self.assertNotIn(("Cara", "technician", "week"), kinds)  # contractors are left out
        # Worked with Zoe yesterday (Dec 15): that day can be rated; today they haven't worked together.
        zoe = [i for i in todo if i["ratee_name"] == "Zoe"]
        self.assertEqual([(i["kind"], i["period_start"]) for i in zoe], [("trainee", "2026-12-15")])
        self.assertEqual(zoe[0]["note"], "Training day 2 of 10")

    def test_contractor_and_office_rules(self, _t):
        self.assertEqual(self._todo(self.contractor), [])
        office = {(i["ratee_name"], i["kind"]) for i in self._todo(self.office)}
        self.assertEqual(office, {("Cassidy", "manager")})
        self.assertEqual({i["ratee_name"] for i in self._todo(self.cassidy)}, set())  # no self-rating

    def test_submit_validates_and_only_once(self, _t):
        c = _client(self.tech)
        item = next(i for i in self._todo(self.tech) if i["kind"] == "team_leader" and i["current"])
        body = {k: item[k] for k in ("ratee_id", "kind", "period", "period_start")}
        r = c.post("/api/ratings/", {**body, "scores": {item["categories"][0]["id"]: 5}}, format="json")
        self.assertEqual(r.status_code, 400)  # every category needed
        r = c.post("/api/ratings/", {**body, "scores": _scores(item, 9)}, format="json")
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/ratings/", {**body, "scores": _scores(item), "comment": "Great"}, format="json")
        self.assertEqual(r.status_code, 201)
        r = c.post("/api/ratings/", {**body, "scores": _scores(item)}, format="json")
        self.assertEqual(r.status_code, 400)
        # Can't rate someone you didn't work with (Ted's only shared visit was deleted / in the future).
        r = c.post(
            "/api/ratings/", {**body, "ratee_id": str(self.tl2.id), "scores": _scores(item)}, format="json"
        )
        self.assertEqual(r.status_code, 400)
        done = next(i for i in self._todo(self.tech) if i["ratee_id"] == item["ratee_id"] and i["current"])
        self.assertTrue(done["done"])

    def test_results_are_anonymous_except_for_admins(self, _t):
        item = next(i for i in self._todo(self.tech) if i["kind"] == "manager" and i["current"])
        _client(self.tech).post(
            "/api/ratings/",
            {**{k: item[k] for k in ("ratee_id", "kind", "period", "period_start")}, "scores": _scores(item, 3), "comment": "Ok"},
            format="json",
        )
        # Cassidy (an admin) sees her own results without names, even via the admin endpoint.
        mine = _client(self.cassidy).get("/api/ratings/mine/").json()
        self.assertEqual(mine["summary"]["count"], 1)
        self.assertEqual(mine["summary"]["overall"], "3.0")
        self.assertNotIn("rater_name", mine["ratings"][0])
        own = _client(self.cassidy).get(f"/api/ratings/people/{self.cassidy.id}/").json()
        self.assertNotIn("rater_name", own["ratings"][0])
        # Peter sees who rated.
        seen = _client(self.peter).get(f"/api/ratings/people/{self.cassidy.id}/").json()
        self.assertEqual(seen["ratings"][0]["rater_name"], "Abby")
        overview = _client(self.peter).get("/api/ratings/overview/").json()["people"]
        self.assertEqual([p["name"] for p in overview], ["Cassidy"])
        # Others can't look.
        self.assertEqual(_client(self.tech).get(f"/api/ratings/people/{self.cassidy.id}/").status_code, 403)
        self.assertEqual(_client(self.tech).get("/api/ratings/overview/").status_code, 403)

    def test_team_leader_sees_own_trainees_only(self, _t):
        HubRating.objects.create(
            rater=self.tl, ratee=self.newbie, kind="trainee", period="day",
            period_start=date(2026, 12, 15), scores=[{"category_id": "x", "name": "Quality", "score": 4}],
        )
        HubRating.objects.create(
            rater=self.tech, ratee=self.tl, kind="team_leader", period="week",
            period_start=date(2026, 12, 13), scores=[{"category_id": "x", "name": "Quality", "score": 2}],
        )
        trainees = _client(self.tl).get("/api/ratings/trainees/").json()["trainees"]
        self.assertEqual([t["name"] for t in trainees], ["Zoe"])
        body = _client(self.tl).get(f"/api/ratings/people/{self.newbie.id}/").json()
        self.assertEqual(body["summary"]["count"], 1)
        self.assertNotIn("rater_name", body["ratings"][0])
        self.assertEqual(_client(self.tl2).get(f"/api/ratings/people/{self.newbie.id}/").status_code, 403)
        self.assertEqual(_client(self.tl2).get(f"/api/ratings/people/{self.tech.id}/").status_code, 403)

    def test_settings(self, _t):
        c = _client(self.peter)
        s = c.get("/api/ratings/settings/").json()
        self.assertEqual(s["manager_id"], str(self.cassidy.id))
        self.assertEqual(s["frequencies"]["trainee"], ["day"])
        cats = s["categories"] + [{"name": "Communication", "applies_to": ["team_leader"], "active": True}]
        r = c.put(
            "/api/ratings/settings/",
            {"manager_id": s["manager_id"], "frequencies": {**s["frequencies"], "manager": ["week", "month"]}, "categories": cats},
            format="json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["frequencies"]["manager"], ["week", "month"])
        self.assertTrue(HubRatingCategory.objects.filter(name="Communication").exists())
        periods = {i["period"] for i in self._todo(self.tech) if i["kind"] == "manager"}
        self.assertEqual(periods, {"week", "month"})
        bad = c.put("/api/ratings/settings/", {"frequencies": {"manager": ["year"]}, "categories": []}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(_client(self.tech).get("/api/ratings/settings/").status_code, 403)

    def test_renamed_category_keeps_its_history(self, _t):
        quality = HubRatingCategory.objects.get(name="Quality")
        self.assertEqual(HubRatingCategory.objects.count(), 5)  # seeded once by the migration
        HubRating.objects.create(
            rater=self.tech, ratee=self.tl, kind="team_leader", period="week",
            period_start=date(2026, 12, 13), scores=[{"category_id": str(quality.id), "name": "Quality", "score": 2}],
        )
        quality.name = "Work quality"
        quality.save()
        HubRating.objects.create(
            rater=self.tech, ratee=self.tl, kind="team_leader", period="week",
            period_start=date(2026, 12, 6), scores=[{"category_id": str(quality.id), "name": "Work quality", "score": 4}],
        )
        body = _client(self.peter).get(f"/api/ratings/people/{self.tl.id}/").json()
        self.assertEqual(body["summary"]["categories"], [{"name": "Work quality", "average": "3.0", "count": 2}])
        self.assertEqual(body["ratings"][0]["scores"][0]["name"], "Work quality")

    def test_monthly_rating_shows_in_recent_range(self, _t):
        HubRating.objects.create(
            rater=self.tech, ratee=self.cassidy, kind="manager", period="month",
            period_start=date(2026, 11, 1), scores=[{"category_id": "x", "name": "Quality", "score": 5}],
        )
        body = _client(self.peter).get("/api/ratings/overview/?from=2026-11-20&to=2026-12-16").json()
        self.assertEqual([p["name"] for p in body["people"]], ["Cassidy"])
        body = _client(self.peter).get("/api/ratings/overview/?from=2026-12-01&to=2026-12-16").json()
        self.assertEqual(body["people"], [])

    def test_trainees_need_real_shared_work(self, _t):
        new_tl = _emp("Nina", "Team Leader", hire_date=date(2026, 12, 14))
        later = _emp("Liam", hire_date=date(2026, 12, 15))
        _visit("V4", [self.tl, new_tl], date(2026, 12, 15))
        _visit("V5", [self.tl, later], date(2026, 12, 18))  # not happened yet
        trainees = _client(self.tl).get("/api/ratings/trainees/").json()["trainees"]
        self.assertEqual([t["name"] for t in trainees], ["Zoe"])
        self.assertEqual(_client(self.tl).get(f"/api/ratings/people/{later.id}/").status_code, 403)

    def test_descriptions_trend_and_reminders(self, _t):
        from hub.models import HubNotification
        from hub.services import ratings as svc

        # Descriptions come from the migration and show in the rating form; admins can edit them.
        item = next(i for i in self._todo(self.tech) if i["kind"] == "team_leader")
        self.assertTrue(item["categories"][0]["description"].startswith("Helps the team"))
        c = _client(self.peter)
        s = c.get("/api/ratings/settings/").json()
        s["categories"][0]["description"] = "  New text  "
        c.put("/api/ratings/settings/", {k: s[k] for k in ("manager_id", "frequencies", "categories")}, format="json")
        self.assertEqual(HubRatingCategory.objects.get(name="Teamwork").description, "New text")

        # Trend: one point per week, oldest first.
        q = HubRatingCategory.objects.get(name="Quality")
        for start, score in ((date(2026, 11, 29), 2), (date(2026, 12, 6), 3), (date(2026, 12, 13), 5)):
            HubRating.objects.create(
                rater=self.tech, ratee=self.tl, kind="team_leader", period="week", period_start=start,
                scores=[{"category_id": str(q.id), "name": "Quality", "score": score}],
            )
        trend = c.get(f"/api/ratings/people/{self.tl.id}/").json()["trend"]
        self.assertEqual([(t["week_start"], t["categories"]["Quality"]) for t in trend],
                         [("2026-11-29", "2.0"), ("2026-12-06", "3.0"), ("2026-12-13", "5.0")])

        # Weekly reminder: bell + email for people with ratings to do, once per week.
        with patch("hub.services.notify_email.send_user_notification_email") as email:
            sent = svc.send_weekly_reminders(TODAY)
            again = svc.send_weekly_reminders(TODAY)
        notes = HubNotification.objects.filter(type="ratings_reminder")
        self.assertEqual(sent, again)
        self.assertEqual(notes.count(), sent)  # second run didn't add more
        self.assertTrue(notes.filter(recipient=self.tech, link="/admin/ratings").exists())
        self.assertFalse(notes.filter(recipient=self.contractor).exists())
        self.assertIn("rating", notes.get(recipient=self.tech).body)
        self.assertTrue(email.called)
