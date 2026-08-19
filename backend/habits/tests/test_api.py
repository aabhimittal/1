"""End-to-end behaviour of the habit, check-in, stats and summary endpoints."""
import datetime

from habits import schedule
from habits.models import CheckIn, Habit

from .utils import ApiTestCase, check, check_offsets, d, frozen, make_habit

NOW = "2026-06-15T12:00:00+00:00"
TODAY = d("2026-06-15")


class HabitCrudTests(ApiTestCase):
    def test_create_and_list_habits(self):
        with frozen(NOW):
            resp = self.client.post(
                "/api/habits/",
                {"name": "Meditate", "emoji": "🧘", "color": "#22c55e"},
                format="json",
            )
            self.assertEqual(resp.status_code, 201)
            resp = self.client.get("/api/habits/")
            self.assertEqual(resp.data["count"], 1)
            habit = resp.data["results"][0]
            self.assertEqual(habit["name"], "Meditate")
            self.assertEqual(habit["current_streak"], 0)
            self.assertFalse(habit["checked_today"])
            self.assertEqual(habit["schedule_label"], "Every day")
            self.assertEqual(habit["today"], "2026-06-15")

    def test_defaults_are_sensible(self):
        with frozen(NOW):
            resp = self.client.post("/api/habits/", {"name": "Plain"}, format="json")
            self.assertEqual(resp.data["schedule_type"], "daily")
            self.assertEqual(resp.data["timezone"], "UTC")
            self.assertEqual(resp.data["freeze_budget"], 0)
            self.assertEqual(resp.data["start_date"], "2026-06-15")
            self.assertEqual(resp.data["weekdays"], [0, 1, 2, 3, 4, 5, 6])

    def test_archived_habits_are_hidden_by_default(self):
        make_habit("Old", archived=True)
        self.assertEqual(self.client.get("/api/habits/").data["count"], 0)
        self.assertEqual(
            self.client.get("/api/habits/?include_archived=1").data["count"], 1
        )

    def test_update_and_delete(self):
        habit = make_habit("Run")
        resp = self.client.patch(
            f"/api/habits/{habit.id}/", {"name": "Jog"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["name"], "Jog")
        self.assertEqual(self.client.delete(f"/api/habits/{habit.id}/").status_code, 204)
        self.assertFalse(Habit.objects.exists())

    def test_deleting_a_habit_takes_its_checkins_with_it(self):
        habit = make_habit()
        check(habit, "2026-06-14", "2026-06-15")
        self.client.delete(f"/api/habits/{habit.id}/")
        self.assertEqual(CheckIn.objects.count(), 0)

    def test_weekdays_round_trip_through_the_api(self):
        resp = self.client.post(
            "/api/habits/",
            {"name": "Gym", "schedule_type": "weekdays", "weekdays": [0, 2, 4]},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["weekdays"], [0, 2, 4])
        self.assertEqual(resp.data["schedule_label"], "Mon, Wed, Fri")
        fetched = self.client.get(f"/api/habits/{resp.data['id']}/")
        self.assertEqual(fetched.data["weekdays"], [0, 2, 4])

    def test_due_only_filters_the_list_to_todays_habits(self):
        with frozen(NOW):  # 2026-06-15 is a Monday
            make_habit("Monday habit", schedule_type="weekdays", weekdays=[0])
            make_habit("Tuesday habit", schedule_type="weekdays", weekdays=[1])
            resp = self.client.get("/api/habits/?due_only=1")
            self.assertEqual([h["name"] for h in resp.data["results"]], ["Monday habit"])

    def test_due_only_does_not_hide_a_habit_from_its_own_detail_view(self):
        with frozen(NOW):
            habit = make_habit("Tuesday habit", schedule_type="weekdays", weekdays=[1])
            resp = self.client.get(f"/api/habits/{habit.id}/?due_only=1")
            self.assertEqual(resp.status_code, 200)

    def test_list_paginates(self):
        Habit.objects.bulk_create([Habit(name=f"H{i}", start_date=TODAY) for i in range(60)])
        resp = self.client.get("/api/habits/")
        self.assertEqual(resp.data["count"], 60)
        self.assertEqual(len(resp.data["results"]), 50)
        self.assertIsNotNone(resp.data["next"])


class CheckInTests(ApiTestCase):
    def test_toggle_checks_and_unchecks_today(self):
        with frozen(NOW):
            habit = make_habit()
            resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {}, format="json")
            self.assertEqual(resp.status_code, 201)
            self.assertTrue(resp.data["checked"])
            self.assertEqual(habit.checkins.count(), 1)

            resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {}, format="json")
            self.assertEqual(resp.status_code, 200)
            self.assertFalse(resp.data["checked"])
            self.assertEqual(habit.checkins.count(), 0)

    def test_toggle_accepts_a_past_date(self):
        with frozen(NOW):
            habit = make_habit()
            resp = self.client.post(
                f"/api/habits/{habit.id}/toggle/", {"date": "2026-06-10"}, format="json"
            )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.data["date"], "2026-06-10")

    def test_duplicate_checkin_returns_conflict(self):
        with frozen(NOW):
            habit = make_habit()
            body = {"date": "2026-06-15"}
            self.assertEqual(
                self.client.post(f"/api/habits/{habit.id}/checkins/", body, format="json").status_code,
                201,
            )
            self.assertEqual(
                self.client.post(f"/api/habits/{habit.id}/checkins/", body, format="json").status_code,
                409,
            )

    def test_checkin_note_is_stored(self):
        with frozen(NOW):
            habit = make_habit()
            resp = self.client.post(
                f"/api/habits/{habit.id}/checkins/",
                {"date": "2026-06-15", "note": "felt great"},
                format="json",
            )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.data["note"], "felt great")

    def test_listing_checkins(self):
        with frozen(NOW):
            habit = make_habit()
            check(habit, "2026-06-14", "2026-06-15")
            resp = self.client.get(f"/api/habits/{habit.id}/checkins/")
            self.assertEqual([c["date"] for c in resp.data], ["2026-06-15", "2026-06-14"])

    def test_delete_checkin_by_id(self):
        habit = make_habit()
        checkin = CheckIn.objects.create(habit=habit, date=TODAY)
        self.assertEqual(self.client.delete(f"/api/checkins/{checkin.id}/").status_code, 204)
        self.assertEqual(habit.checkins.count(), 0)

    def test_deleting_a_missing_checkin_is_a_404(self):
        self.assertEqual(self.client.delete("/api/checkins/9999/").status_code, 404)


class StatsTests(ApiTestCase):
    def test_stats_endpoint(self):
        with frozen(NOW):
            habit = make_habit("Write")
            check_offsets(habit, [0, 1, 3], TODAY)
            resp = self.client.get(f"/api/habits/{habit.id}/stats/?days=7")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data["current_streak"], 2)
            self.assertEqual(resp.data["longest_streak"], 2)
            self.assertEqual(resp.data["total_checkins"], 3)
            self.assertEqual(resp.data["streak_unit"], "days")
            self.assertEqual(len(resp.data["history"]), 7)
            self.assertTrue(resp.data["history"][-1]["checked"])

    def test_history_marks_days_the_habit_was_not_due(self):
        with frozen(NOW):  # Monday
            habit = make_habit(schedule_type="weekdays", weekdays=[0])
            resp = self.client.get(f"/api/habits/{habit.id}/stats/?days=7")
            due = [row["due"] for row in resp.data["history"]]
            self.assertEqual(due, [False] * 6 + [True])

    def test_history_length_follows_the_days_parameter(self):
        with frozen(NOW):
            habit = make_habit()
            for days in (1, 30, 365):
                resp = self.client.get(f"/api/habits/{habit.id}/stats/?days={days}")
                self.assertEqual(len(resp.data["history"]), days)

    def test_stats_reports_the_habits_own_timezone_and_today(self):
        with frozen("2026-06-16T05:00:00+00:00"):
            habit = make_habit(timezone="America/Los_Angeles")
            resp = self.client.get(f"/api/habits/{habit.id}/stats/")
            self.assertEqual(resp.data["timezone"], "America/Los_Angeles")
            self.assertEqual(resp.data["today"], "2026-06-15")

    def test_weekly_target_stats_report_weeks(self):
        with frozen(NOW):
            habit = make_habit(schedule_type="weekly_target", weekly_target=2)
            check(habit, "2026-06-08", "2026-06-10", "2026-06-15")
            resp = self.client.get(f"/api/habits/{habit.id}/stats/")
            self.assertEqual(resp.data["streak_unit"], "weeks")
            self.assertEqual(resp.data["current_streak"], 1)


class SummaryTests(ApiTestCase):
    def test_summary_endpoint(self):
        with frozen(NOW):
            a = make_habit("A")
            make_habit("B")
            check(a, TODAY)
            resp = self.client.get("/api/summary/")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data["total_habits"], 2)
            self.assertEqual(resp.data["done_today"], 1)
            self.assertEqual(len(resp.data["habits"][0]["week"]), 7)

    def test_summary_counts_only_habits_due_today(self):
        with frozen(NOW):  # Monday
            make_habit("Mon", schedule_type="weekdays", weekdays=[0])
            make_habit("Tue", schedule_type="weekdays", weekdays=[1])
            resp = self.client.get("/api/summary/")
            self.assertEqual(resp.data["total_habits"], 2)
            self.assertEqual(resp.data["due_today"], 1)

    def test_summary_due_only_narrows_the_list(self):
        with frozen(NOW):
            make_habit("Mon", schedule_type="weekdays", weekdays=[0])
            make_habit("Tue", schedule_type="weekdays", weekdays=[1])
            resp = self.client.get("/api/summary/?due_only=1")
            self.assertEqual([h["name"] for h in resp.data["habits"]], ["Mon"])

    def test_summary_marks_non_due_days_in_the_week_strip(self):
        with frozen(NOW):
            make_habit("Mon", schedule_type="weekdays", weekdays=[0])
            week = self.client.get("/api/summary/").data["habits"][0]["week"]
            self.assertEqual([day["due"] for day in week], [False] * 6 + [True])

    def test_summary_excludes_archived_habits(self):
        make_habit("Live")
        make_habit("Archived", archived=True)
        self.assertEqual(self.client.get("/api/summary/").data["total_habits"], 1)

    def test_summary_of_an_empty_account(self):
        resp = self.client.get("/api/summary/")
        self.assertEqual(resp.data["total_habits"], 0)
        self.assertEqual(resp.data["done_today"], 0)
        self.assertEqual(resp.data["habits"], [])

    def test_summary_flags_habits_at_risk(self):
        with frozen(NOW):
            habit = make_habit("Streaky")
            check_offsets(habit, [1, 2, 3], TODAY)  # a live streak, not done today
            resp = self.client.get("/api/summary/")
            self.assertEqual(resp.data["at_risk"], 1)
            self.assertTrue(resp.data["habits"][0]["at_risk"])
            self.assertIn("streak ends", resp.data["habits"][0]["risk_reason"])

    def test_a_habit_done_today_is_not_at_risk(self):
        with frozen(NOW):
            habit = make_habit("Done")
            check_offsets(habit, [0, 1, 2], TODAY)
            resp = self.client.get("/api/summary/")
            self.assertEqual(resp.data["at_risk"], 0)


class ScheduleIntegrationTests(ApiTestCase):
    """The schedule kinds, exercised through the real endpoints."""

    def test_weekday_habit_keeps_its_streak_over_the_weekend(self):
        with frozen("2026-06-08T12:00:00+00:00"):  # Monday
            habit = make_habit(schedule_type="weekdays", weekdays=[0, 2, 4])
            check(habit, "2026-06-01", "2026-06-03", "2026-06-05", "2026-06-08")
            resp = self.client.get(f"/api/habits/{habit.id}/stats/")
            self.assertEqual(resp.data["current_streak"], 4)

    def test_interval_habit_streak(self):
        with frozen("2026-06-15T12:00:00+00:00"):
            habit = make_habit(
                schedule_type="interval", interval_days=3, start_date=d("2026-06-03")
            )
            check(habit, "2026-06-03", "2026-06-06", "2026-06-09", "2026-06-12", "2026-06-15")
            resp = self.client.get(f"/api/habits/{habit.id}/stats/")
            self.assertEqual(resp.data["current_streak"], 5)
            self.assertEqual(resp.data["schedule_label"], "Every 3 days")

    def test_start_date_can_be_set_explicitly_for_backfilled_history(self):
        with frozen(NOW):
            resp = self.client.post(
                "/api/habits/",
                {
                    "name": "Backfilled",
                    "schedule_type": "interval",
                    "interval_days": 2,
                    "start_date": "2026-01-01",
                },
                format="json",
            )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.data["start_date"], "2026-01-01")


class LocalTodayConsistencyTests(ApiTestCase):
    """The same instant must produce one answer across every endpoint."""

    def test_all_endpoints_agree_on_today(self):
        with frozen("2026-06-16T05:00:00+00:00"):  # 22:00 on the 15th in LA
            habit = make_habit(timezone="America/Los_Angeles")
            self.client.post(f"/api/habits/{habit.id}/toggle/", {}, format="json")

            detail = self.client.get(f"/api/habits/{habit.id}/")
            stats = self.client.get(f"/api/habits/{habit.id}/stats/")
            summary = self.client.get("/api/summary/")

            self.assertEqual(detail.data["today"], "2026-06-15")
            self.assertTrue(detail.data["checked_today"])
            self.assertEqual(stats.data["today"], "2026-06-15")
            self.assertEqual(stats.data["history"][-1]["date"], "2026-06-15")
            self.assertTrue(stats.data["history"][-1]["checked"])
            self.assertTrue(summary.data["habits"][0]["checked_today"])
            self.assertEqual(summary.data["habits"][0]["week"][-1]["date"], "2026-06-15")


class LargeHistoryTests(ApiTestCase):
    def test_ten_years_of_history_stays_correct_and_responsive(self):
        with frozen(NOW):
            habit = make_habit()
            start = TODAY - datetime.timedelta(days=3999)
            CheckIn.objects.bulk_create(
                [
                    CheckIn(habit=habit, date=start + datetime.timedelta(days=i))
                    for i in range(4000)
                ]
            )
            resp = self.client.get(f"/api/habits/{habit.id}/stats/?days=365")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data["total_checkins"], 4000)
            self.assertEqual(resp.data["longest_streak"], 4000)
            self.assertEqual(resp.data["completion_rate_30d"], 1.0)
            # The live streak walk is capped so a dashboard render stays bounded
            # no matter how much history accumulates behind it.
            self.assertEqual(resp.data["current_streak"], schedule.MAX_LOOKBACK_DAYS)
