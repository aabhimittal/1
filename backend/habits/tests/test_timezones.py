"""Day boundaries in the user's zone, not the server's.

The original implementation asked ``datetime.date.today()`` on a UTC server,
which quietly assigns an evening check-in in the Americas to tomorrow and then
rejects tomorrow as a future date. Everything here exists to keep that fixed.
"""
import datetime

from django.test import TestCase

from habits import clock
from habits.models import Habit

from .utils import ApiTestCase, check, d, frozen, make_habit


class LocalDateTests(TestCase):
    def test_two_zones_can_be_on_different_dates_at_the_same_instant(self):
        # 06:00 UTC on New Year's Day: already evening in Kiritimati (+14),
        # still New Year's Eve on the other side of the date line (-12).
        with frozen("2026-01-01T06:00:00+00:00"):
            east = make_habit("East", timezone="Pacific/Kiritimati")
            west = make_habit("West", timezone="Etc/GMT+12")
            self.assertEqual(east.local_today(), d("2026-01-01"))
            self.assertEqual(west.local_today(), d("2025-12-31"))

    def test_late_evening_checkin_lands_on_the_local_date(self):
        # 22:00 in Los Angeles is already tomorrow in UTC. This is the exact
        # case that used to file a check-in under the wrong day.
        with frozen("2026-06-16T05:00:00+00:00"):
            habit = make_habit(timezone="America/Los_Angeles")
            self.assertEqual(habit.local_today(), d("2026-06-15"))
            self.assertEqual(clock.today_in("UTC"), d("2026-06-16"))

    def test_early_morning_checkin_lands_on_the_local_date(self):
        # 08:00 in Sydney is still the previous day in UTC.
        with frozen("2026-06-15T22:00:00+00:00"):
            habit = make_habit(timezone="Australia/Sydney")
            self.assertEqual(habit.local_today(), d("2026-06-16"))
            self.assertEqual(clock.today_in("UTC"), d("2026-06-15"))

    def test_sub_hour_offsets_resolve_correctly(self):
        # Kathmandu is UTC+05:45; at 18:20 UTC it is already past midnight.
        with frozen("2026-06-15T18:20:00+00:00"):
            habit = make_habit(timezone="Asia/Kathmandu")
            self.assertEqual(habit.local_today(), d("2026-06-16"))

    def test_chatham_quarter_hour_offset(self):
        # Chatham Islands run at UTC+12:45 in winter.
        with frozen("2026-06-15T11:20:00+00:00"):
            habit = make_habit(timezone="Pacific/Chatham")
            self.assertEqual(habit.local_today(), d("2026-06-16"))

    def test_unknown_stored_zone_falls_back_to_utc_instead_of_crashing(self):
        # A zone can be withdrawn by a later tzdata release. A dashboard must
        # keep rendering; only new writes need to be strict.
        habit = make_habit(timezone="UTC")
        Habit.objects.filter(pk=habit.pk).update(timezone="Mars/Olympus_Mons")
        habit.refresh_from_db()
        with frozen("2026-06-15T12:00:00+00:00"):
            self.assertEqual(habit.local_today(), d("2026-06-15"))

    def test_naive_instants_are_treated_as_utc(self):
        naive = datetime.datetime(2026, 6, 15, 12, 0)
        self.assertEqual(clock.today_in("UTC", naive), d("2026-06-15"))


class DaylightSavingTests(TestCase):
    """DST does not change how many *days* there are, only how long they are."""

    def test_spring_forward_day_is_23_hours(self):
        start, end = clock.day_bounds(d("2026-03-08"), "America/New_York")
        self.assertEqual((end - start), datetime.timedelta(hours=23))

    def test_fall_back_day_is_25_hours(self):
        start, end = clock.day_bounds(d("2026-11-01"), "America/New_York")
        self.assertEqual((end - start), datetime.timedelta(hours=25))

    def test_half_hour_dst_shift(self):
        # Lord Howe Island shifts by 30 minutes, not an hour, so its transition
        # days are 23.5 and 24.5 hours long.
        start, end = clock.day_bounds(d("2026-10-04"), "Australia/Lord_Howe")
        self.assertEqual(end - start, datetime.timedelta(hours=23, minutes=30))
        start, end = clock.day_bounds(d("2026-04-05"), "Australia/Lord_Howe")
        self.assertEqual(end - start, datetime.timedelta(hours=24, minutes=30))

    def test_day_with_no_local_midnight_still_resolves(self):
        # Chile springs forward at midnight, so 2026-09-06 00:00 never happens
        # locally. Resolving it must not raise.
        start, end = clock.day_bounds(d("2026-09-06"), "America/Santiago")
        self.assertEqual(end - start, datetime.timedelta(hours=23))

    def test_streak_is_unbroken_across_a_spring_forward(self):
        with frozen("2026-03-09T16:00:00+00:00"):
            habit = make_habit(timezone="America/New_York")
            check(habit, "2026-03-07", "2026-03-08", "2026-03-09")
            self.assertEqual(habit.local_today(), d("2026-03-09"))
            self.assertEqual(habit.current_streak().length, 3)

    def test_streak_is_unbroken_across_a_fall_back(self):
        with frozen("2026-11-02T16:00:00+00:00"):
            habit = make_habit(timezone="America/New_York")
            check(habit, "2026-10-31", "2026-11-01", "2026-11-02")
            self.assertEqual(habit.current_streak().length, 3)

    def test_local_date_is_correct_in_the_repeated_hour(self):
        # 01:30 EDT and 01:30 EST on 2026-11-01 are two different instants an
        # hour apart; both are the same local date.
        for instant in ("2026-11-01T05:30:00+00:00", "2026-11-01T06:30:00+00:00"):
            with frozen(instant):
                self.assertEqual(clock.today_in("America/New_York"), d("2026-11-01"))


class TimezoneApiTests(ApiTestCase):
    def test_toggle_uses_the_habits_local_today(self):
        with frozen("2026-06-16T05:00:00+00:00"):  # 22:00 on the 15th in LA
            habit = make_habit(timezone="America/Los_Angeles")
            resp = self.client.post(f"/api/habits/{habit.id}/toggle/", {}, format="json")
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.data["date"], "2026-06-15")

    def test_utc_today_is_rejected_as_future_for_a_habit_behind_utc(self):
        # The server's own date is genuinely in this user's future.
        with frozen("2026-06-16T05:00:00+00:00"):
            habit = make_habit(timezone="America/Los_Angeles")
            resp = self.client.post(
                f"/api/habits/{habit.id}/toggle/", {"date": "2026-06-16"}, format="json"
            )
            self.assertEqual(resp.status_code, 400)
            self.assertIn("future", str(resp.data).lower())

    def test_a_habit_ahead_of_utc_may_check_in_on_the_utc_tomorrow(self):
        with frozen("2026-06-15T22:00:00+00:00"):  # already the 16th in Sydney
            habit = make_habit(timezone="Australia/Sydney")
            resp = self.client.post(
                f"/api/habits/{habit.id}/toggle/", {"date": "2026-06-16"}, format="json"
            )
            self.assertEqual(resp.status_code, 201)

    def test_summary_reports_each_habits_own_today(self):
        with frozen("2026-01-01T06:00:00+00:00"):
            make_habit("East", timezone="Pacific/Kiritimati")
            make_habit("West", timezone="Etc/GMT+12")
            resp = self.client.get("/api/summary/")
            days = {h["name"]: h["today"] for h in resp.data["habits"]}
            self.assertEqual(days, {"East": "2026-01-01", "West": "2025-12-31"})

    def test_summary_display_date_follows_the_tz_parameter(self):
        with frozen("2026-01-01T06:00:00+00:00"):
            make_habit(timezone="UTC")
            self.assertEqual(self.client.get("/api/summary/").data["date"], "2026-01-01")
            resp = self.client.get("/api/summary/?tz=Etc/GMT%2B12")
            self.assertEqual(resp.data["date"], "2025-12-31")

    def test_unknown_display_timezone_falls_back_to_utc(self):
        with frozen("2026-01-01T06:00:00+00:00"):
            make_habit(timezone="UTC")
            resp = self.client.get("/api/summary/?tz=Nowhere/Special")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data["date"], "2026-01-01")

    def test_changing_a_habits_zone_moves_its_notion_of_today(self):
        with frozen("2026-06-16T05:00:00+00:00"):
            habit = make_habit(timezone="UTC")
            self.assertEqual(habit.local_today(), d("2026-06-16"))
            resp = self.client.patch(
                f"/api/habits/{habit.id}/",
                {"timezone": "America/Los_Angeles"},
                format="json",
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data["today"], "2026-06-15")

    def test_unknown_timezone_is_rejected_on_write(self):
        resp = self.client.post(
            "/api/habits/", {"name": "Nope", "timezone": "Middle/Earth"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("timezone", resp.data)

    def test_timezone_is_case_sensitive_as_iana_defines_it(self):
        resp = self.client.post(
            "/api/habits/", {"name": "Nope", "timezone": "america/los_angeles"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
