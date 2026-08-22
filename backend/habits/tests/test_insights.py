"""Insights: weekday breakdown, momentum and what is about to break today."""
import datetime

from django.test import TestCase

from habits import insights
from habits.schedule import Schedule
from habits import schedule as sched_mod

from .utils import ApiTestCase, check, d, frozen, make_habit

NOW = "2026-06-15T12:00:00+00:00"  # a Monday
TODAY = d("2026-06-15")


class WeekdayBreakdownTests(TestCase):
    def test_rates_are_computed_per_weekday(self):
        sched = Schedule()
        # Four Mondays in the window, two of them done.
        checked = {d("2026-06-15"), d("2026-06-01")}
        rows = insights.weekday_breakdown(sched, checked, TODAY, window_days=28)
        monday = rows[0]
        self.assertEqual(monday["label"], "Monday")
        self.assertEqual(monday["due"], 4)
        self.assertEqual(monday["completed"], 2)
        self.assertEqual(monday["rate"], 0.5)

    def test_days_the_habit_is_not_due_report_no_history(self):
        sched = Schedule(
            kind=sched_mod.WEEKDAYS, weekday_mask=sched_mod.weekdays_to_mask([0])
        )
        rows = insights.weekday_breakdown(sched, set(), TODAY, window_days=28)
        self.assertEqual(rows[0]["due"], 4)
        self.assertEqual([r["due"] for r in rows[1:]], [0] * 6)

    def test_best_and_worst_ignore_weekdays_with_no_history(self):
        sched = Schedule(
            kind=sched_mod.WEEKDAYS, weekday_mask=sched_mod.weekdays_to_mask([0, 2])
        )
        checked = {d("2026-06-15"), d("2026-06-08"), d("2026-06-01")}  # every Monday
        payload = insights.for_habit(
            make_habit(schedule_type="weekdays", weekdays=[0, 2]),
            today=TODAY, window_days=21, checked=checked,
        )
        self.assertEqual(payload["best_weekday"]["label"], "Monday")
        self.assertEqual(payload["worst_weekday"]["label"], "Wednesday")

    def test_ties_break_deterministically(self):
        # Two weekdays with identical rates must always resolve the same way;
        # an answer that flips between refreshes reads as a bug.
        sched = Schedule()
        rows = insights.weekday_breakdown(sched, set(), TODAY, window_days=28)
        for _ in range(5):
            self.assertEqual(insights._extreme(rows, best=True)["weekday"], 0)
            self.assertEqual(insights._extreme(rows, best=False)["weekday"], 0)

    def test_no_history_at_all_yields_no_best_or_worst_day(self):
        sched = Schedule(kind=sched_mod.WEEKDAYS, weekday_mask=0)
        rows = insights.weekday_breakdown(sched, set(), TODAY, window_days=28)
        self.assertIsNone(insights._extreme(rows, best=True))


class MomentumTests(ApiTestCase):
    def test_improving_habits_trend_upward(self):
        with frozen(NOW):
            habit = make_habit()
            # Sparse in the older window, dense in the recent one.
            check(habit, *[TODAY - datetime.timedelta(days=i) for i in range(0, 14)])
            check(habit, *[TODAY - datetime.timedelta(days=i) for i in (20, 25)])
            resp = self.client.get(f"/api/habits/{habit.id}/insights/?window=14")
        self.assertEqual(resp.data["trend"], "rising")
        self.assertGreater(resp.data["momentum"], 0)

    def test_lapsing_habits_trend_downward(self):
        with frozen(NOW):
            habit = make_habit()
            check(habit, *[TODAY - datetime.timedelta(days=i) for i in range(14, 28)])
            resp = self.client.get(f"/api/habits/{habit.id}/insights/?window=14")
        self.assertEqual(resp.data["trend"], "falling")
        self.assertLess(resp.data["momentum"], 0)

    def test_a_steady_habit_is_reported_as_steady(self):
        with frozen(NOW):
            habit = make_habit()
            check(habit, *[TODAY - datetime.timedelta(days=i) for i in range(0, 28)])
            resp = self.client.get(f"/api/habits/{habit.id}/insights/?window=14")
        self.assertEqual(resp.data["trend"], "steady")
        self.assertEqual(resp.data["momentum"], 0.0)

    def test_a_brand_new_habit_is_steady_not_falling(self):
        with frozen(NOW):
            habit = make_habit()
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertEqual(resp.data["trend"], "steady")
        self.assertEqual(resp.data["completion_rate"], 0.0)


class RiskTests(ApiTestCase):
    def test_a_live_streak_due_today_is_at_risk(self):
        with frozen(NOW):
            habit = make_habit()
            check(habit, "2026-06-13", "2026-06-14")
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertTrue(resp.data["at_risk"])
        self.assertIn("2-day streak", resp.data["risk_reason"])

    def test_a_habit_already_done_today_is_not_at_risk(self):
        with frozen(NOW):
            habit = make_habit()
            check(habit, "2026-06-14", "2026-06-15")
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertFalse(resp.data["at_risk"])

    def test_a_habit_not_due_today_is_not_at_risk(self):
        with frozen(NOW):  # Monday
            habit = make_habit(schedule_type="weekdays", weekdays=[1])  # Tuesdays
            check(habit, "2026-06-09")
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertFalse(resp.data["at_risk"])

    def test_a_habit_with_no_streak_to_lose_is_not_flagged(self):
        with frozen(NOW):
            habit = make_habit()
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertFalse(resp.data["at_risk"])

    def test_an_available_freeze_is_mentioned_in_the_reason(self):
        with frozen(NOW):
            habit = make_habit(freeze_budget=1)
            check(habit, "2026-06-13", "2026-06-14")
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertTrue(resp.data["at_risk"])
        self.assertIn("freeze", resp.data["risk_reason"])

    def test_a_weekly_target_needing_every_remaining_day_is_at_risk(self):
        with frozen("2026-06-19T12:00:00+00:00"):  # Friday
            habit = make_habit(schedule_type="weekly_target", weekly_target=3)
            check(habit, "2026-06-15")  # one of three done, three days left
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertTrue(resp.data["at_risk"])
        self.assertIn("this week's target", resp.data["risk_reason"])

    def test_a_weekly_target_that_is_out_of_reach_says_so(self):
        with frozen("2026-06-20T12:00:00+00:00"):  # Saturday
            habit = make_habit(schedule_type="weekly_target", weekly_target=3)
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertTrue(resp.data["at_risk"])
        self.assertIn("no longer be met", resp.data["risk_reason"])

    def test_a_met_weekly_target_is_not_at_risk(self):
        with frozen("2026-06-19T12:00:00+00:00"):
            habit = make_habit(schedule_type="weekly_target", weekly_target=2)
            check(habit, "2026-06-15", "2026-06-17")
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertFalse(resp.data["at_risk"])

    def test_a_comfortable_weekly_target_is_not_at_risk(self):
        with frozen(NOW):  # Monday, whole week ahead
            habit = make_habit(schedule_type="weekly_target", weekly_target=3)
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertFalse(resp.data["at_risk"])


class InsightsFeedTests(ApiTestCase):
    def test_the_feed_summarises_every_habit(self):
        with frozen(NOW):
            a = make_habit("Rising")
            b = make_habit("At risk")
            check(a, *[TODAY - datetime.timedelta(days=i) for i in range(0, 14)])
            check(b, "2026-06-13", "2026-06-14")
            resp = self.client.get("/api/insights/?window=14")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["habit_count"], 2)
        self.assertEqual([r["name"] for r in resp.data["at_risk"]], ["At risk"])
        self.assertIn("Rising", resp.data["rising"])
        self.assertGreater(resp.data["average_completion"], 0)

    def test_the_feed_handles_an_empty_account(self):
        resp = self.client.get("/api/insights/")
        self.assertEqual(resp.data["habit_count"], 0)
        self.assertEqual(resp.data["average_completion"], 0.0)
        self.assertEqual(resp.data["at_risk"], [])

    def test_archived_habits_are_left_out(self):
        make_habit("Archived", archived=True)
        self.assertEqual(self.client.get("/api/insights/").data["habit_count"], 0)

    def test_per_habit_insights_report_the_schedule(self):
        with frozen(NOW):
            habit = make_habit(schedule_type="weekly_target", weekly_target=4)
            resp = self.client.get(f"/api/habits/{habit.id}/insights/")
        self.assertEqual(resp.data["schedule_label"], "4× per week")
        self.assertEqual(len(resp.data["weekday_breakdown"]), 7)
