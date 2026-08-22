"""Failure modes a service meets in production but never in a demo.

Malformed query strings, hostile input sizes, two clients writing the same row
at once, a dashboard that polls, and a caller that never stops. None of these
should produce a 500, and none should quietly corrupt a streak.
"""
import datetime
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.throttling import SimpleRateThrottle

from habits.models import MAX_BACKFILL_DAYS, CheckIn, Habit
from habits.serializers import CheckInSerializer

from .utils import ApiTestCase, check, d, frozen, make_habit

NOW = "2026-06-15T12:00:00+00:00"
TODAY = d("2026-06-15")


class MalformedQueryParameterTests(ApiTestCase):
    """``int(request.query_params[...])`` is a 500 waiting for its first crawler."""

    def setUp(self):
        super().setUp()
        self.habit = make_habit()

    def test_non_numeric_days_is_a_400(self):
        resp = self.client.get(f"/api/habits/{self.habit.id}/stats/?days=abc")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("days", resp.data)

    def test_out_of_range_days_is_a_400(self):
        for value in (0, -1, 366, 10**9):
            resp = self.client.get(f"/api/habits/{self.habit.id}/stats/?days={value}")
            self.assertEqual(resp.status_code, 400, value)

    def test_empty_days_falls_back_to_the_default(self):
        resp = self.client.get(f"/api/habits/{self.habit.id}/stats/?days=")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["history"]), 91)

    def test_float_days_is_rejected_rather_than_truncated(self):
        resp = self.client.get(f"/api/habits/{self.habit.id}/stats/?days=7.5")
        self.assertEqual(resp.status_code, 400)

    def test_repeated_parameter_does_not_crash(self):
        resp = self.client.get(f"/api/habits/{self.habit.id}/stats/?days=7&days=30")
        self.assertEqual(resp.status_code, 200)

    def test_out_of_range_insight_window_is_a_400(self):
        for value in ("abc", 0, 6, 400):
            resp = self.client.get(f"/api/habits/{self.habit.id}/insights/?window={value}")
            self.assertEqual(resp.status_code, 400, value)

    def test_malformed_toggle_date_is_a_400(self):
        for value in ("not-a-date", "2026-13-01", "2026-02-30", "15/06/2026", "2026-06-15T12:00"):
            resp = self.client.post(
                f"/api/habits/{self.habit.id}/toggle/", {"date": value}, format="json"
            )
            self.assertEqual(resp.status_code, 400, value)

    def test_null_toggle_date_falls_back_to_today(self):
        with frozen(NOW):
            resp = self.client.post(
                f"/api/habits/{self.habit.id}/toggle/", {"date": None}, format="json"
            )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.data["date"], "2026-06-15")


class InputValidationTests(ApiTestCase):
    def test_blank_and_whitespace_names_are_rejected(self):
        for name in ("", "   ", "\t\n"):
            resp = self.client.post("/api/habits/", {"name": name}, format="json")
            self.assertEqual(resp.status_code, 400, repr(name))

    def test_surrounding_whitespace_is_stripped(self):
        resp = self.client.post("/api/habits/", {"name": "  Read  "}, format="json")
        self.assertEqual(resp.data["name"], "Read")

    def test_overlong_name_is_rejected(self):
        resp = self.client.post("/api/habits/", {"name": "x" * 121}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_invalid_colors_are_rejected(self):
        for color in ("red", "#12345", "javascript:alert(1)", "#gggggg", ""):
            resp = self.client.post(
                "/api/habits/", {"name": "C", "color": color}, format="json"
            )
            self.assertEqual(resp.status_code, 400, color)

    def test_short_and_long_hex_colors_are_both_accepted(self):
        for color in ("#fff", "#6366f1", "#ABCDEF"):
            resp = self.client.post(
                "/api/habits/", {"name": f"C{color}", "color": color}, format="json"
            )
            self.assertEqual(resp.status_code, 201, color)

    def test_weekday_numbers_are_bounded(self):
        for days in ([7], [-1], [0, 9]):
            resp = self.client.post(
                "/api/habits/",
                {"name": "W", "schedule_type": "weekdays", "weekdays": days},
                format="json",
            )
            self.assertEqual(resp.status_code, 400, days)

    def test_weekday_schedule_needs_at_least_one_day(self):
        resp = self.client.post(
            "/api/habits/",
            {"name": "W", "schedule_type": "weekdays", "weekdays": []},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("weekday_mask", resp.data)

    def test_interval_bounds(self):
        for value in (0, -3, 366):
            resp = self.client.post(
                "/api/habits/",
                {"name": "I", "schedule_type": "interval", "interval_days": value},
                format="json",
            )
            self.assertEqual(resp.status_code, 400, value)

    def test_weekly_target_bounds(self):
        for value in (0, 8):
            resp = self.client.post(
                "/api/habits/",
                {"name": "T", "schedule_type": "weekly_target", "weekly_target": value},
                format="json",
            )
            self.assertEqual(resp.status_code, 400, value)

    def test_unknown_schedule_type_is_rejected(self):
        resp = self.client.post(
            "/api/habits/", {"name": "S", "schedule_type": "hourly"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_overlong_note_is_rejected(self):
        with frozen(NOW):
            habit = make_habit()
            resp = self.client.post(
                f"/api/habits/{habit.id}/checkins/",
                {"date": "2026-06-15", "note": "x" * 281},
                format="json",
            )
            self.assertEqual(resp.status_code, 400)


class UnicodeTests(ApiTestCase):
    def test_multi_codepoint_emoji_survives_the_round_trip(self):
        # A family emoji is seven code points joined by zero-width joiners; a
        # field sized for "one emoji" truncates it into a different picture.
        family = "\U0001F468‍\U0001F469‍\U0001F467‍\U0001F466"
        resp = self.client.post(
            "/api/habits/", {"name": "Family time", "emoji": family}, format="json"
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["emoji"], family)

    def test_skin_tone_modifier_survives(self):
        emoji = "\U0001F3C3\U0001F3FD"  # runner with a skin-tone modifier
        resp = self.client.post(
            "/api/habits/", {"name": "Run", "emoji": emoji}, format="json"
        )
        self.assertEqual(resp.data["emoji"], emoji)

    def test_right_to_left_and_cjk_names_are_preserved(self):
        for name in ("اقرأ كل يوم", "毎日読書", "Læse hver dag", "Читать"):
            resp = self.client.post("/api/habits/", {"name": name}, format="json")
            self.assertEqual(resp.status_code, 201, name)
            self.assertEqual(resp.data["name"], name)

    def test_name_length_is_counted_in_characters_not_bytes(self):
        # 120 CJK characters is 360 bytes but a legal 120-character name.
        resp = self.client.post("/api/habits/", {"name": "書" * 120}, format="json")
        self.assertEqual(resp.status_code, 201)


class BackfillBoundsTests(ApiTestCase):
    def test_absurdly_old_dates_are_rejected(self):
        with frozen(NOW):
            habit = make_habit()
            for date in ("0001-01-01", "1900-01-01"):
                resp = self.client.post(
                    f"/api/habits/{habit.id}/toggle/", {"date": date}, format="json"
                )
                self.assertEqual(resp.status_code, 400, date)

    def test_the_backfill_boundary_is_inclusive(self):
        with frozen(NOW):
            habit = make_habit()
            edge = TODAY - datetime.timedelta(days=MAX_BACKFILL_DAYS)
            resp = self.client.post(
                f"/api/habits/{habit.id}/toggle/", {"date": edge.isoformat()}, format="json"
            )
            self.assertEqual(resp.status_code, 201)

            just_past = (edge - datetime.timedelta(days=1)).isoformat()
            resp = self.client.post(
                f"/api/habits/{habit.id}/toggle/", {"date": just_past}, format="json"
            )
            self.assertEqual(resp.status_code, 400)


class ModelInvariantTests(TestCase):
    """The rules hold on every write path, not just the ones with a serializer."""

    def test_saving_an_invalid_habit_directly_raises(self):
        for kwargs in (
            {"name": "  "},
            {"name": "X", "color": "nope"},
            {"name": "X", "timezone": "Nowhere/Special"},
            {"name": "X", "interval_days": 0},
            {"name": "X", "weekly_target": 12},
        ):
            with self.assertRaises(DjangoValidationError, msg=kwargs):
                Habit.objects.create(**kwargs)

    def test_duplicate_checkins_are_impossible_at_the_database_level(self):
        habit = make_habit()
        CheckIn.objects.create(habit=habit, date=TODAY)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CheckIn.objects.create(habit=habit, date=TODAY)

    def test_start_date_defaults_to_the_habits_local_today(self):
        with frozen("2026-06-16T05:00:00+00:00"):
            habit = Habit.objects.create(name="LA", timezone="America/Los_Angeles")
            self.assertEqual(habit.start_date, d("2026-06-15"))


class ConcurrencyTests(ApiTestCase):
    """Two clients writing the same day at the same moment.

    The interleaving is forced at the exact window that used to be unsafe: the
    gap between "does this check-in exist?" and the insert that follows it.
    """

    def setUp(self):
        super().setUp()
        self.habit = make_habit()

    def _racing_validate(self, habit):
        original = CheckInSerializer.validate_date

        def validate(serializer_self, value):
            value = original(serializer_self, value)
            # Another request lands between validation and the write.
            CheckIn.objects.get_or_create(habit=habit, date=value)
            return value

        return patch.object(CheckInSerializer, "validate_date", validate)

    def test_losing_the_race_on_create_returns_409_not_500(self):
        with frozen(NOW), self._racing_validate(self.habit):
            resp = self.client.post(
                f"/api/habits/{self.habit.id}/checkins/",
                {"date": "2026-06-15"},
                format="json",
            )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(self.habit.checkins.count(), 1)

    def test_losing_the_race_on_toggle_does_not_crash(self):
        with frozen(NOW), self._racing_validate(self.habit):
            resp = self.client.post(
                f"/api/habits/{self.habit.id}/toggle/", {}, format="json"
            )
        self.assertIn(resp.status_code, (200, 201))
        self.assertEqual(self.habit.checkins.count(), 0)  # the toggle undid it

    def test_an_integrity_error_becomes_a_409(self):
        with patch(
            "habits.views.CheckIn.objects.get_or_create",
            side_effect=IntegrityError("duplicate key"),
        ):
            with frozen(NOW):
                resp = self.client.post(
                    f"/api/habits/{self.habit.id}/checkins/",
                    {"date": "2026-06-15"},
                    format="json",
                )
        self.assertEqual(resp.status_code, 409)

    def test_a_model_validation_error_becomes_a_400(self):
        with patch(
            "habits.views.CheckIn.objects.get_or_create",
            side_effect=DjangoValidationError({"date": ["nope"]}),
        ):
            with frozen(NOW):
                resp = self.client.post(
                    f"/api/habits/{self.habit.id}/checkins/",
                    {"date": "2026-06-15"},
                    format="json",
                )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("date", resp.data)


class QueryBudgetTests(ApiTestCase):
    """Dashboard cost must not grow with the number of habits.

    ``values_list`` on a prefetched relation issues a fresh query every time,
    so the original streak lookup turned one dashboard into N+1 round trips.
    """

    def _seed(self, count):
        with frozen(NOW):
            for i in range(count):
                habit = make_habit(f"Habit {i}")
                check(habit, TODAY, TODAY - datetime.timedelta(days=1))

    def test_summary_query_count_is_flat(self):
        self._seed(3)
        with frozen(NOW), self.assertNumQueries(2):  # habits + prefetched check-ins
            self.client.get("/api/summary/")

        self._seed(25)
        with frozen(NOW), self.assertNumQueries(2):
            self.client.get("/api/summary/")

    def test_habit_list_query_count_is_flat(self):
        self._seed(20)
        with frozen(NOW), self.assertNumQueries(3):  # count + habits + check-ins
            self.client.get("/api/habits/")

    def test_insights_feed_query_count_is_flat(self):
        self._seed(20)
        with frozen(NOW), self.assertNumQueries(2):
            self.client.get("/api/insights/")


class ConditionalRequestTests(ApiTestCase):
    def test_summary_returns_an_etag_and_honours_it(self):
        with frozen(NOW):
            make_habit()
            first = self.client.get("/api/summary/")
            etag = first["ETag"]
            self.assertTrue(etag)

            second = self.client.get("/api/summary/", HTTP_IF_NONE_MATCH=etag)
            self.assertEqual(second.status_code, 304)
            self.assertEqual(second["ETag"], etag)

    def test_the_etag_changes_when_the_data_does(self):
        with frozen(NOW):
            habit = make_habit()
            etag = self.client.get("/api/summary/")["ETag"]
            check(habit, TODAY)
            self.assertNotEqual(self.client.get("/api/summary/")["ETag"], etag)

    def test_a_stale_etag_gets_a_full_response(self):
        with frozen(NOW):
            make_habit()
            resp = self.client.get("/api/summary/", HTTP_IF_NONE_MATCH='"stale"')
            self.assertEqual(resp.status_code, 200)


class ThrottleTests(ApiTestCase):
    """Rate limits, patched where DRF actually reads them.

    ``SimpleRateThrottle.THROTTLE_RATES`` is bound to the class when the module
    is imported, so ``override_settings`` alone silently changes nothing and the
    test passes for the wrong reason.
    """

    def rates(self, **overrides):
        return patch.object(SimpleRateThrottle, "THROTTLE_RATES", overrides)

    def test_a_runaway_client_is_throttled(self):
        with self.rates(anon="3/min", sync="3/min"):
            statuses = [self.client.get("/api/summary/").status_code for _ in range(5)]
        self.assertEqual(statuses[:3], [200, 200, 200])
        self.assertEqual(statuses[3], 429)

    def test_bulk_endpoints_have_their_own_tighter_budget(self):
        with self.rates(anon="100/min", sync="2/min"):
            body = {"operations": []}
            statuses = [
                self.client.post("/api/sync/", body, format="json").status_code
                for _ in range(4)
            ]
        self.assertEqual(statuses[:2], [200, 200])
        self.assertEqual(statuses[2], 429)

    def test_the_general_budget_does_not_throttle_the_bulk_scope(self):
        # A tight general limit must not be what stops a sync; the scopes are
        # counted separately.
        with self.rates(anon="1/min", sync="100/min"):
            self.client.get("/api/summary/")
            resp = self.client.post("/api/sync/", {"operations": []}, format="json")
        self.assertEqual(resp.status_code, 200)

    def test_configured_rates_are_wired_up(self):
        self.assertEqual(
            set(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]), {"anon", "sync"}
        )
        self.assertIn(
            "rest_framework.throttling.AnonRateThrottle",
            settings.REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"],
        )


class SecuritySettingsTests(TestCase):
    def test_production_refuses_to_boot_with_the_bundled_secret_key(self):
        # Importing settings with DEBUG off and no key must fail loudly, rather
        # than serving traffic signed with a key that is public in this repo.
        import importlib

        from django.core.exceptions import ImproperlyConfigured

        with patch.dict(
            "os.environ", {"DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": ""}, clear=False
        ):
            import os

            os.environ.pop("DJANGO_SECRET_KEY")
            with self.assertRaises(ImproperlyConfigured):
                importlib.reload(importlib.import_module("config.settings"))

        # Restore the module for the rest of the suite.
        with patch.dict("os.environ", {"DJANGO_DEBUG": "1"}, clear=False):
            importlib.reload(importlib.import_module("config.settings"))
