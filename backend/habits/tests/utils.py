"""Shared fixtures for the test suite.

Every test that touches a day boundary pins the clock. Real "now" makes a test
that passes all afternoon fail at 23:59 in someone else's timezone, and those
are precisely the bugs this suite exists to catch.
"""
import contextlib
import datetime
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase

from habits import schedule
from habits.models import CheckIn, Habit

UTC = datetime.timezone.utc


@contextlib.contextmanager
def frozen(instant):
    """Pin the clock. Accepts an ISO string or a datetime; naive means UTC."""
    if isinstance(instant, str):
        instant = datetime.datetime.fromisoformat(instant)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    with patch("habits.clock.now", return_value=instant):
        yield instant


def make_habit(name="Test habit", **kwargs):
    """Create a habit, translating ``weekdays=[0,2,4]`` into its bitmask."""
    weekdays = kwargs.pop("weekdays", None)
    if weekdays is not None:
        kwargs["weekday_mask"] = schedule.weekdays_to_mask(weekdays)
    return Habit.objects.create(name=name, **kwargs)


def check(habit, *days):
    """Record check-ins for the given dates (accepts dates or ISO strings)."""
    rows = [
        CheckIn(
            habit=habit,
            date=datetime.date.fromisoformat(d) if isinstance(d, str) else d,
        )
        for d in days
    ]
    CheckIn.objects.bulk_create(rows)
    return rows


def check_offsets(habit, offsets, today):
    """Record check-ins at day-offsets back from ``today``."""
    return check(habit, *[today - datetime.timedelta(days=o) for o in offsets])


def d(iso):
    return datetime.date.fromisoformat(iso)


class ApiTestCase(APITestCase):
    """Base class that clears throttle state so tests can't starve each other.

    Rate-limit history lives in the process cache and outlives a test's
    database rollback, so one heavy test could otherwise 429 the next one.
    """

    def setUp(self):
        super().setUp()
        cache.clear()

    def tearDown(self):
        cache.clear()
        super().tearDown()
