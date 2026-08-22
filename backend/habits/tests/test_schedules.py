"""Schedule semantics: due days, streaks and completion for each schedule kind."""
import datetime

from django.test import TestCase

from habits import schedule
from habits.schedule import Schedule

from .utils import d


class DailyScheduleTests(TestCase):
    def setUp(self):
        self.sched = Schedule(kind=schedule.DAILY)

    def test_every_day_is_due(self):
        for offset in range(14):
            self.assertTrue(self.sched.is_due(d("2026-01-01") + datetime.timedelta(days=offset)))

    def test_streak_counts_consecutive_days_ending_today(self):
        checked = {d("2026-05-10"), d("2026-05-11"), d("2026-05-12")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-05-12")).length, 3)

    def test_unfinished_today_does_not_break_the_streak(self):
        checked = {d("2026-05-10"), d("2026-05-11")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-05-12")).length, 2)

    def test_missing_yesterday_does_break_the_streak(self):
        checked = {d("2026-05-09"), d("2026-05-10")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-05-12")).length, 0)

    def test_no_history_is_a_zero_streak(self):
        self.assertEqual(self.sched.current_streak(set(), d("2026-05-12")).length, 0)
        self.assertEqual(self.sched.longest_streak(set()), 0)

    def test_streak_reports_days_as_its_unit(self):
        self.assertEqual(self.sched.current_streak(set(), d("2026-05-12")).unit, "days")


class WeekdayScheduleTests(TestCase):
    """Mon/Wed/Fri. 2026-06-01 is a Monday."""

    def setUp(self):
        self.sched = Schedule(
            kind=schedule.WEEKDAYS, weekday_mask=schedule.weekdays_to_mask([0, 2, 4])
        )

    def test_only_selected_weekdays_are_due(self):
        due = [day for day in (d("2026-06-01") + datetime.timedelta(days=i) for i in range(7))
               if self.sched.is_due(day)]
        self.assertEqual([x.isoformat() for x in due],
                         ["2026-06-01", "2026-06-03", "2026-06-05"])

    def test_skipped_weekdays_do_not_break_the_streak(self):
        # Mon, Wed, Fri done; the Tuesday and Thursday between them were never
        # expected, and must not count as misses.
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-05")).length, 3)

    def test_missing_a_due_weekday_breaks_the_streak(self):
        checked = {d("2026-06-01"), d("2026-06-05")}  # Wednesday skipped
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-05")).length, 1)

    def test_streak_survives_a_weekend_gap(self):
        # Friday then the following Monday: four calendar days apart, but
        # consecutive as far as this schedule is concerned.
        checked = {d("2026-06-05"), d("2026-06-08")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-08")).length, 2)

    def test_non_due_day_pending_falls_back_to_last_due_day(self):
        # Saturday: nothing is expected, so the streak reflects Friday.
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-06")).length, 3)

    def test_checkin_on_a_non_due_day_is_ignored_by_the_streak(self):
        checked = {d("2026-06-02")}  # a Tuesday, not on the schedule
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-02")).length, 0)

    def test_longest_streak_ignores_non_due_days(self):
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05"), d("2026-06-10")}
        self.assertEqual(self.sched.longest_streak(checked), 3)

    def test_completion_rate_only_counts_due_days(self):
        # Seven days contain three due days; two done is two thirds, not 2/7.
        checked = {d("2026-06-01"), d("2026-06-03")}
        rate = self.sched.completion_rate(checked, d("2026-06-07"), days=7)
        self.assertAlmostEqual(rate, 0.667, places=3)

    def test_empty_weekday_mask_has_no_due_days(self):
        empty = Schedule(kind=schedule.WEEKDAYS, weekday_mask=0)
        self.assertFalse(empty.is_due(d("2026-06-01")))
        self.assertIsNone(empty.due_on_or_before(d("2026-06-01")))
        self.assertEqual(empty.current_streak({d("2026-06-01")}, d("2026-06-01")).length, 0)

    def test_describe_collapses_all_seven_days_to_daily(self):
        every = Schedule(kind=schedule.WEEKDAYS, weekday_mask=schedule.ALL_WEEKDAYS)
        self.assertEqual(every.describe(), "Every day")
        self.assertEqual(self.sched.describe(), "Mon, Wed, Fri")


class IntervalScheduleTests(TestCase):
    def setUp(self):
        self.sched = Schedule(
            kind=schedule.INTERVAL, interval_days=3, anchor=d("2026-06-01")
        )

    def test_due_every_n_days_from_the_anchor(self):
        self.assertTrue(self.sched.is_due(d("2026-06-01")))
        self.assertFalse(self.sched.is_due(d("2026-06-02")))
        self.assertFalse(self.sched.is_due(d("2026-06-03")))
        self.assertTrue(self.sched.is_due(d("2026-06-04")))
        self.assertTrue(self.sched.is_due(d("2026-06-07")))

    def test_days_before_the_anchor_are_never_due(self):
        self.assertFalse(self.sched.is_due(d("2026-05-29")))
        self.assertIsNone(self.sched.due_on_or_before(d("2026-05-31")))

    def test_streak_counts_interval_days_only(self):
        checked = {d("2026-06-01"), d("2026-06-04"), d("2026-06-07")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-07")).length, 3)

    def test_missing_one_interval_day_breaks_the_streak(self):
        checked = {d("2026-06-01"), d("2026-06-07")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-07")).length, 1)

    def test_streak_walks_back_from_the_last_due_day_not_today(self):
        # 2026-06-09 isn't a due day; the schedule's most recent obligation was
        # the 7th, and it was met.
        checked = {d("2026-06-04"), d("2026-06-07")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-09")).length, 2)

    def test_streak_stops_cleanly_at_the_anchor(self):
        checked = {d("2026-06-01"), d("2026-06-04")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-04")).length, 2)

    def test_interval_of_one_behaves_like_daily(self):
        daily = Schedule(kind=schedule.INTERVAL, interval_days=1, anchor=d("2026-06-01"))
        checked = {d("2026-06-01"), d("2026-06-02"), d("2026-06-03")}
        self.assertEqual(daily.current_streak(checked, d("2026-06-03")).length, 3)

    def test_describe_names_common_intervals(self):
        self.assertEqual(self.sched.describe(), "Every 3 days")
        self.assertEqual(
            Schedule(kind=schedule.INTERVAL, interval_days=2).describe(), "Every other day"
        )
        self.assertEqual(
            Schedule(kind=schedule.INTERVAL, interval_days=1).describe(), "Every day"
        )

    def test_long_interval_spans_month_boundaries(self):
        monthly = Schedule(
            kind=schedule.INTERVAL, interval_days=30, anchor=d("2026-01-15")
        )
        self.assertTrue(monthly.is_due(d("2026-02-14")))
        self.assertTrue(monthly.is_due(d("2026-03-16")))
        self.assertFalse(monthly.is_due(d("2026-02-15")))


class WeeklyTargetTests(TestCase):
    """3× per week. Weeks run Monday to Sunday; 2026-06-01 is a Monday."""

    def setUp(self):
        self.sched = Schedule(kind=schedule.WEEKLY_TARGET, weekly_target=3)

    def test_streak_is_measured_in_weeks(self):
        self.assertEqual(self.sched.unit, "weeks")
        result = self.sched.current_streak(set(), d("2026-06-07"))
        self.assertEqual(result.unit, "weeks")

    def test_any_day_counts_toward_the_target(self):
        for offset in range(7):
            self.assertTrue(self.sched.is_due(d("2026-06-01") + datetime.timedelta(days=offset)))

    def test_met_weeks_accumulate(self):
        checked = {
            d("2026-06-01"), d("2026-06-03"), d("2026-06-05"),  # week 1
            d("2026-06-08"), d("2026-06-10"), d("2026-06-12"),  # week 2
        }
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-14")).length, 2)

    def test_current_week_still_achievable_is_pending_not_broken(self):
        # Wednesday, nothing done yet this week: four days left, target of
        # three still reachable, so last week's streak stands.
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        result = self.sched.current_streak(checked, d("2026-06-10"))
        self.assertEqual(result.length, 1)

    def test_current_week_that_can_no_longer_be_met_breaks_the_streak(self):
        # Saturday with nothing done: two days left, three needed. Reporting a
        # live streak here would be a lie the user discovers on Monday.
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        result = self.sched.current_streak(checked, d("2026-06-13"))
        self.assertEqual(result.length, 0)

    def test_current_week_counts_once_the_target_is_met(self):
        checked = {d("2026-06-08"), d("2026-06-09"), d("2026-06-10")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-10")).length, 1)

    def test_exceeding_the_target_still_counts_one_week(self):
        checked = {d("2026-06-08") + datetime.timedelta(days=i) for i in range(7)}
        self.assertEqual(self.sched.current_streak(checked, d("2026-06-14")).length, 1)

    def test_longest_streak_counts_weeks(self):
        checked = set()
        for week in range(3):  # three good weeks
            monday = d("2026-06-01") + datetime.timedelta(weeks=week)
            checked |= {monday, monday + datetime.timedelta(days=2), monday + datetime.timedelta(days=4)}
        checked |= {d("2026-06-29")}  # a fourth week with only one
        self.assertEqual(self.sched.longest_streak(checked), 3)

    def test_completion_rate_scores_against_the_weekly_target(self):
        # A full week hitting exactly the target is 100%, not 3/7.
        checked = {d("2026-06-01"), d("2026-06-03"), d("2026-06-05")}
        self.assertEqual(self.sched.completion_rate(checked, d("2026-06-07"), days=7), 1.0)

    def test_completion_rate_caps_overachievement_at_one(self):
        checked = {d("2026-06-01") + datetime.timedelta(days=i) for i in range(7)}
        self.assertEqual(self.sched.completion_rate(checked, d("2026-06-07"), days=7), 1.0)

    def test_week_progress_reports_what_is_left(self):
        checked = {d("2026-06-08")}
        done, target, possible = self.sched.week_progress(checked, d("2026-06-09"))
        self.assertEqual((done, target), (1, 3))
        self.assertEqual(possible, 1 + 5)  # Tuesday: five days still to come

    def test_describe(self):
        self.assertEqual(self.sched.describe(), "3× per week")


class WeekBoundaryTests(TestCase):
    def test_week_start_is_monday(self):
        self.assertEqual(schedule.week_start(d("2026-06-07")), d("2026-06-01"))  # Sunday
        self.assertEqual(schedule.week_start(d("2026-06-01")), d("2026-06-01"))  # Monday

    def test_weekly_streak_spans_the_new_year(self):
        # 2026-12-28 is the Monday of ISO week 53; the next week starts in 2027.
        sched = Schedule(kind=schedule.WEEKLY_TARGET, weekly_target=2)
        checked = {
            d("2026-12-28"), d("2026-12-30"),  # week of Dec 28
            d("2027-01-04"), d("2027-01-06"),  # week of Jan 4
        }
        self.assertEqual(sched.current_streak(checked, d("2027-01-10")).length, 2)


class MaskConversionTests(TestCase):
    def test_round_trips(self):
        for days in ([], [0], [6], [0, 2, 4], list(range(7))):
            mask = schedule.weekdays_to_mask(days)
            self.assertEqual(schedule.mask_to_weekdays(mask), sorted(days))

    def test_duplicate_weekdays_collapse(self):
        self.assertEqual(schedule.weekdays_to_mask([1, 1, 1]), schedule.weekdays_to_mask([1]))


class CalendarEdgeTests(TestCase):
    """The calendar's awkward corners, walked with a daily schedule."""

    def setUp(self):
        self.sched = Schedule(kind=schedule.DAILY)

    def test_streak_spans_a_leap_day(self):
        checked = {d("2028-02-28"), d("2028-02-29"), d("2028-03-01")}
        self.assertEqual(self.sched.current_streak(checked, d("2028-03-01")).length, 3)

    def test_streak_spans_february_in_a_common_year(self):
        checked = {d("2026-02-27"), d("2026-02-28"), d("2026-03-01")}
        self.assertEqual(self.sched.current_streak(checked, d("2026-03-01")).length, 3)

    def test_missing_the_leap_day_breaks_the_streak(self):
        checked = {d("2028-02-28"), d("2028-03-01")}
        self.assertEqual(self.sched.current_streak(checked, d("2028-03-01")).length, 1)

    def test_streak_spans_the_new_year(self):
        checked = {d("2026-12-30"), d("2026-12-31"), d("2027-01-01")}
        self.assertEqual(self.sched.current_streak(checked, d("2027-01-01")).length, 3)

    def test_streak_walk_is_bounded(self):
        # Ten years of unbroken daily history: the walk must terminate at the
        # lookback cap rather than running as long as the data allows.
        start = d("2010-01-01")
        checked = {start + datetime.timedelta(days=i) for i in range(6000)}
        today = start + datetime.timedelta(days=5999)
        result = self.sched.current_streak(checked, today)
        self.assertLessEqual(result.length, schedule.MAX_LOOKBACK_DAYS)
        self.assertGreater(result.length, 3000)

    def test_completion_rate_of_a_zero_length_window_is_zero(self):
        self.assertEqual(self.sched.completion_rate({d("2026-06-01")}, d("2026-06-01"), 0), 0.0)

    def test_completion_rate_ignores_history_outside_the_window(self):
        checked = {d("2026-06-01"), d("2026-04-01")}
        self.assertAlmostEqual(
            self.sched.completion_rate(checked, d("2026-06-30"), days=30), 1 / 30, places=3
        )
