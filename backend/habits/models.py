import datetime
import re

from django.core.exceptions import ValidationError
from django.db import models

from . import clock, schedule

HEX_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

# How far back a check-in may be backfilled. Retroactive logging is a real use
# case, but an unbounded date lets one bad client write a row in year 0001 and
# drag every streak walk and heatmap along with it.
MAX_BACKFILL_DAYS = 3650

MAX_INTERVAL_DAYS = 365
MAX_FREEZE_BUDGET = 31


class Habit(models.Model):
    """A recurring habit the user wants to build, checked off day by day."""

    SCHEDULE_CHOICES = [
        (schedule.DAILY, "Every day"),
        (schedule.WEEKDAYS, "Specific weekdays"),
        (schedule.INTERVAL, "Every N days"),
        (schedule.WEEKLY_TARGET, "N times per week"),
    ]

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    emoji = models.CharField(max_length=16, blank=True, default="")
    color = models.CharField(max_length=7, default="#6366f1")
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    # A habit's day boundary belongs to the person doing it, not to the server.
    # Without this a user in UTC-8 checking in after 4pm gets tomorrow's date.
    timezone = models.CharField(max_length=64, default="UTC")

    schedule_type = models.CharField(
        max_length=16, choices=SCHEDULE_CHOICES, default=schedule.DAILY
    )
    # Bitmask, Mon=bit 0 … Sun=bit 6. Compact to store and index; the API
    # exposes it as a plain list of weekday numbers.
    weekday_mask = models.PositiveSmallIntegerField(default=schedule.ALL_WEEKDAYS)
    interval_days = models.PositiveSmallIntegerField(default=1)
    weekly_target = models.PositiveSmallIntegerField(default=1)
    # Freezes granted per calendar month; each absorbs one missed due day.
    freeze_budget = models.PositiveSmallIntegerField(default=0)
    # Anchor for "every N days" and the earliest day the habit counts from.
    start_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["archived", "-created_at"]
        indexes = [models.Index(fields=["archived", "-created_at"])]

    def __str__(self):
        return self.name

    # -- validation -----------------------------------------------------------

    def clean(self):
        errors = {}
        self.name = (self.name or "").strip()
        if not self.name:
            errors["name"] = "Name cannot be blank."
        if not HEX_COLOR.match(self.color or ""):
            errors["color"] = "Color must be a hex value like #6366f1."
        if not clock.is_known_timezone(self.timezone or ""):
            errors["timezone"] = f"Unknown IANA time zone: {self.timezone!r}."
        if self.schedule_type not in schedule.KINDS:
            errors["schedule_type"] = f"Unknown schedule type: {self.schedule_type!r}."
        if not 0 <= self.weekday_mask <= schedule.ALL_WEEKDAYS:
            errors["weekday_mask"] = "Weekdays must be between 0 and 6."
        if self.schedule_type == schedule.WEEKDAYS and not self.weekday_mask:
            errors["weekday_mask"] = "Pick at least one weekday."
        if not 1 <= self.interval_days <= MAX_INTERVAL_DAYS:
            errors["interval_days"] = f"Interval must be 1–{MAX_INTERVAL_DAYS} days."
        if not 1 <= self.weekly_target <= 7:
            errors["weekly_target"] = "Weekly target must be between 1 and 7."
        if not 0 <= self.freeze_budget <= MAX_FREEZE_BUDGET:
            errors["freeze_budget"] = f"Freeze budget must be 0–{MAX_FREEZE_BUDGET}."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.start_date is None:
            self.start_date = self.local_today()
        # Validate on every write so the admin, a management command and a
        # shell session are all held to the same rules as the API.
        self.full_clean(validate_unique=False)
        super().save(*args, **kwargs)

    # -- time -----------------------------------------------------------------

    def local_today(self, at=None):
        """Today's date as the person doing this habit would name it."""
        return clock.today_in(self.timezone, at)

    @property
    def schedule(self):
        return schedule.Schedule.for_habit(self)

    # -- history --------------------------------------------------------------

    def checked_dates(self):
        """All checked dates as a set.

        Reads from the prefetch cache when the caller prefetched ``checkins``.
        Going through ``values_list`` here would issue a fresh query per habit
        and quietly turn a dashboard render into an N+1.
        """
        cache = getattr(self, "_prefetched_objects_cache", {})
        if "checkins" in cache:
            return {c.date for c in cache["checkins"]}
        return set(self.checkins.values_list("date", flat=True))

    def current_streak(self, today=None, checked=None):
        today = today or self.local_today()
        checked = self.checked_dates() if checked is None else checked
        return self.schedule.current_streak(checked, today)

    def longest_streak(self, checked=None):
        checked = self.checked_dates() if checked is None else checked
        return self.schedule.longest_streak(checked)

    def completion_rate(self, days=30, today=None, checked=None):
        today = today or self.local_today()
        checked = self.checked_dates() if checked is None else checked
        return self.schedule.completion_rate(checked, today, days)

    def is_due_today(self, today=None):
        return self.schedule.is_due(today or self.local_today())

    def earliest_allowed_checkin(self, today=None):
        today = today or self.local_today()
        return today - datetime.timedelta(days=MAX_BACKFILL_DAYS)


class CheckIn(models.Model):
    """A single day's completion of a habit."""

    habit = models.ForeignKey(Habit, related_name="checkins", on_delete=models.CASCADE)
    date = models.DateField()
    note = models.CharField(max_length=280, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["habit", "date"], name="unique_habit_date")
        ]
        indexes = [models.Index(fields=["habit", "date"])]

    def __str__(self):
        return f"{self.habit.name} @ {self.date}"


class IdempotencyRecord(models.Model):
    """Replay protection for mutating requests from unreliable clients.

    A phone that loses signal mid-request cannot tell a lost request from a lost
    response, so it retries. Retrying a toggle would silently undo it. Clients
    send an ``Idempotency-Key``; the first request's outcome is stored and
    replayed verbatim for any retry carrying the same key.
    """

    key = models.CharField(max_length=200, unique=True)
    # Hash of the request body: the same key with a different payload is a
    # client bug, and answering it with the old response would hide the bug.
    fingerprint = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField()
    response = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.key} -> {self.status_code}"
