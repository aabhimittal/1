"""Streak freezes: a missed day absorbed from a monthly budget.

Freezes are computed during the streak walk rather than stored, so the same
history always produces the same answer. That property is what these tests
mostly exist to pin down — a freeze that gets "spent" twice, or spent by a
background job that didn't run, is worse than no freeze at all.
"""
from django.test import TestCase

from habits import schedule
from habits.schedule import Schedule

from .utils import ApiTestCase, check, d, frozen, make_habit


class DailyFreezeTests(TestCase):
    def sched(self, budget):
        return Schedule(kind=schedule.DAILY, freeze_budget=budget)

    def test_without_a_budget_a_miss_still_breaks_the_streak(self):
        checked = {d("2026-05-08"), d("2026-05-09"), d("2026-05-11")}
        result = self.sched(0).current_streak(checked, d("2026-05-11"))
        self.assertEqual(result.length, 1)
        self.assertEqual(result.freezes_used, 0)
        self.assertFalse(result.protected)

    def test_one_freeze_absorbs_one_missed_day(self):
        # The 10th was missed; the run either side of it stays joined.
        checked = {d("2026-05-08"), d("2026-05-09"), d("2026-05-11")}
        result = self.sched(1).current_streak(checked, d("2026-05-11"))
        self.assertEqual(result.length, 3)
        self.assertEqual(result.freezes_used, 1)
        self.assertTrue(result.protected)

    def test_a_freeze_does_not_count_as_a_completed_day(self):
        # Three days done plus one frozen is a streak of three, not four.
        checked = {d("2026-05-08"), d("2026-05-09"), d("2026-05-11")}
        self.assertEqual(self.sched(1).current_streak(checked, d("2026-05-11")).length, 3)

    def test_budget_is_exhausted_by_a_second_miss_in_the_same_month(self):
        # Misses on the 10th and the 7th, one freeze: the older gap breaks it.
        checked = {d("2026-05-05"), d("2026-05-06"), d("2026-05-08"), d("2026-05-09"), d("2026-05-11")}
        result = self.sched(1).current_streak(checked, d("2026-05-11"))
        self.assertEqual(result.length, 3)
        self.assertEqual(result.freezes_used, 1)

    def test_two_freeze_budget_absorbs_two_misses(self):
        checked = {d("2026-05-05"), d("2026-05-06"), d("2026-05-08"), d("2026-05-09"), d("2026-05-11")}
        result = self.sched(2).current_streak(checked, d("2026-05-11"))
        self.assertEqual(result.length, 5)
        self.assertEqual(result.freezes_used, 2)

    def test_budget_refreshes_each_calendar_month(self):
        # One miss in June and one in May, with a budget of one per month:
        # each month pays for its own.
        checked = {
            d("2026-05-29"), d("2026-05-30"),          # 31 May missed
            d("2026-06-01"), d("2026-06-02"),          # 3 June missed
            d("2026-06-04"), d("2026-06-05"),
        }
        result = self.sched(1).current_streak(checked, d("2026-06-05"))
        self.assertEqual(result.length, 6)
        self.assertEqual(result.freezes_used, 2)

    def test_freezes_are_spent_newest_first(self):
        # With one freeze and two misses in a month, the recent gap is the one
        # that gets covered — that is the one the user is looking at today.
        checked = {d("2026-05-02"), d("2026-05-05"), d("2026-05-06")}
        result = self.sched(1).current_streak(checked, d("2026-05-06"))
        self.assertEqual(result.length, 2)  # 5th and 6th, with the 4th frozen

    def test_an_unfinished_today_never_consumes_a_freeze(self):
        checked = {d("2026-05-10"), d("2026-05-11")}
        result = self.sched(1).current_streak(checked, d("2026-05-12"))
        self.assertEqual(result.length, 2)
        self.assertEqual(result.freezes_used, 0)
        self.assertFalse(result.protected)

    def test_freezes_never_inflate_the_longest_streak(self):
        checked = {d("2026-05-08"), d("2026-05-09"), d("2026-05-11")}
        self.assertEqual(self.sched(5).longest_streak(checked), 2)

    def test_freezes_are_not_spent_on_days_before_the_first_checkin(self):
        # Walking back past the earliest check-in would consume a fresh freeze
        # for every prior month, reporting a "protected" streak built entirely
        # out of days when the habit did not exist.
        checked = {d("2026-05-10"), d("2026-05-11")}
        result = self.sched(1).current_streak(checked, d("2026-05-11"))
        self.assertEqual(result.length, 2)
        self.assertEqual(result.freezes_used, 0)
        self.assertFalse(result.protected)

    def test_a_generous_budget_cannot_manufacture_a_streak_from_nothing(self):
        # No history at all: there is no run for a freeze to protect.
        result = self.sched(31).current_streak(set(), d("2026-05-11"))
        self.assertEqual(result.length, 0)

    def test_freezes_respect_the_schedule(self):
        # Mon/Wed/Fri with one freeze: only the missed Wednesday is a gap, and
        # the Tuesday between never needed covering.
        sched = Schedule(
            kind=schedule.WEEKDAYS,
            weekday_mask=schedule.weekdays_to_mask([0, 2, 4]),
            freeze_budget=1,
        )
        checked = {d("2026-06-01"), d("2026-06-05")}
        result = sched.current_streak(checked, d("2026-06-05"))
        self.assertEqual(result.length, 2)
        self.assertEqual(result.freezes_used, 1)


class WeeklyFreezeTests(TestCase):
    def sched(self, budget):
        return Schedule(kind=schedule.WEEKLY_TARGET, weekly_target=3, freeze_budget=budget)

    def test_a_freeze_absorbs_a_missed_week(self):
        checked = {
            d("2026-06-01"), d("2026-06-03"), d("2026-06-05"),   # week of Jun 1: met
            d("2026-06-09"),                                      # week of Jun 8: missed
            d("2026-06-15"), d("2026-06-17"), d("2026-06-19"),   # week of Jun 15: met
        }
        result = self.sched(1).current_streak(checked, d("2026-06-21"))
        self.assertEqual(result.length, 2)
        self.assertEqual(result.freezes_used, 1)

    def test_freezes_are_not_spent_on_weeks_before_the_first_checkin(self):
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        result = self.sched(1).current_streak(checked, d("2026-06-07"))
        self.assertEqual(result.length, 1)
        self.assertEqual(result.freezes_used, 0)

    def test_without_a_budget_a_missed_week_breaks_the_streak(self):
        checked = {
            d("2026-06-01"), d("2026-06-03"), d("2026-06-05"),
            d("2026-06-09"),
            d("2026-06-15"), d("2026-06-17"), d("2026-06-19"),
        }
        self.assertEqual(self.sched(0).current_streak(checked, d("2026-06-21")).length, 1)

    def test_a_freeze_can_cover_an_unsalvageable_current_week(self):
        # Saturday with nothing done this week: the target is out of reach, but
        # a freeze keeps last week's run alive.
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        result = self.sched(1).current_streak(checked, d("2026-06-13"))
        self.assertEqual(result.length, 1)
        self.assertEqual(result.freezes_used, 1)


class FreezeApiTests(ApiTestCase):
    def test_stats_reports_freeze_usage(self):
        with frozen("2026-05-11T12:00:00+00:00"):
            habit = make_habit(freeze_budget=1)
            check(habit, "2026-05-08", "2026-05-09", "2026-05-11")
            resp = self.client.get(f"/api/habits/{habit.id}/stats/")
            self.assertEqual(resp.data["current_streak"], 3)
            self.assertEqual(resp.data["freezes_used"], 1)
            self.assertTrue(resp.data["streak_protected"])
            self.assertEqual(resp.data["longest_streak"], 2)

    def test_summary_flags_a_protected_streak(self):
        with frozen("2026-05-11T12:00:00+00:00"):
            habit = make_habit(freeze_budget=1)
            check(habit, "2026-05-08", "2026-05-09", "2026-05-11")
            resp = self.client.get("/api/summary/")
            self.assertTrue(resp.data["habits"][0]["streak_protected"])

    def test_freeze_budget_is_bounded(self):
        for budget in (-1, 99):
            resp = self.client.post(
                "/api/habits/", {"name": "Nope", "freeze_budget": budget}, format="json"
            )
            self.assertEqual(resp.status_code, 400, budget)
