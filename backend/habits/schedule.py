"""Schedule semantics: which days a habit is due, and how its streak counts.

A habit is not always a daily habit. "Gym on Mon/Wed/Fri" should not lose its
streak every Tuesday, and "read three times a week" is not a per-day question
at all — the user picks the days, so the streak has to be measured in weeks.
This module keeps that reasoning in one place, away from the ORM and the views,
so it can be unit-tested against the calendar's nastier corners.

Four kinds are supported:

``daily``          every day is due.
``weekdays``       specific weekdays are due (Mon=0 … Sun=6).
``interval``       every N days, counting from the habit's start date.
``weekly_target``  any N days per week; streaks advance one *week* at a time.

Streak freezes
--------------
A habit may carry a per-calendar-month budget of freezes. Walking a streak
backwards, a missed due day is absorbed by a freeze if that day's month still
has budget left. Nothing is persisted: the same history always yields the same
answer, so there is no nightly job to run and nothing to repair after downtime.
Freezes are consumed newest-first, which is what a user expects when they look
at "protected" on today's dashboard.
"""
import datetime
from dataclasses import dataclass

DAILY = "daily"
WEEKDAYS = "weekdays"
INTERVAL = "interval"
WEEKLY_TARGET = "weekly_target"

KINDS = [DAILY, WEEKDAYS, INTERVAL, WEEKLY_TARGET]

# Streaks are walked day by day (or week by week); this caps the walk so a
# corrupt or hostile date can never spin the CPU. Ten years of daily history
# is far beyond any real habit and still finishes in microseconds.
MAX_LOOKBACK_DAYS = 3660

ONE_DAY = datetime.timedelta(days=1)
ONE_WEEK = datetime.timedelta(days=7)

ALL_WEEKDAYS = 0b1111111  # Mon..Sun


def week_start(day):
    """The Monday of ``day``'s week."""
    return day - datetime.timedelta(days=day.weekday())


def mask_to_weekdays(mask):
    """Bitmask -> sorted weekday numbers, Mon=0."""
    return [d for d in range(7) if mask & (1 << d)]


def weekdays_to_mask(days):
    mask = 0
    for d in days:
        mask |= 1 << d
    return mask


@dataclass(frozen=True)
class StreakResult:
    """Outcome of a streak walk.

    ``unit`` is "days" for per-day schedules and "weeks" for weekly targets, so
    a client can render "5 weeks" without re-deriving the schedule kind.
    ``protected`` means the streak only survives because a freeze absorbed a
    miss — worth surfacing, since the user is one slip from a real break.
    """

    length: int
    unit: str
    freezes_used: int
    protected: bool


@dataclass(frozen=True)
class Schedule:
    """Immutable view of a habit's schedule. Cheap to build, safe to share."""

    kind: str = DAILY
    weekday_mask: int = ALL_WEEKDAYS
    interval_days: int = 1
    weekly_target: int = 1
    anchor: datetime.date = None
    freeze_budget: int = 0

    @classmethod
    def for_habit(cls, habit):
        return cls(
            kind=habit.schedule_type,
            weekday_mask=habit.weekday_mask,
            interval_days=habit.interval_days,
            weekly_target=habit.weekly_target,
            anchor=habit.start_date,
            freeze_budget=habit.freeze_budget,
        )

    # -- shape of the schedule ------------------------------------------------

    @property
    def unit(self):
        return "weeks" if self.kind == WEEKLY_TARGET else "days"

    @property
    def is_weekly(self):
        return self.kind == WEEKLY_TARGET

    def describe(self):
        """Short human label, e.g. "Mon, Wed, Fri" or "3× per week"."""
        if self.kind == DAILY:
            return "Every day"
        if self.kind == WEEKDAYS:
            names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            picked = mask_to_weekdays(self.weekday_mask)
            if len(picked) == 7:
                return "Every day"
            return ", ".join(names[d] for d in picked) or "Never"
        if self.kind == INTERVAL:
            if self.interval_days == 1:
                return "Every day"
            if self.interval_days == 2:
                return "Every other day"
            return f"Every {self.interval_days} days"
        return f"{self.weekly_target}× per week"

    # -- due-day arithmetic ---------------------------------------------------

    def is_due(self, day):
        """Is ``day`` a day this habit is expected to be done?

        Weekly-target habits answer True for every day: the user chooses which
        days to spend, so any day is a legitimate opportunity. Whether the
        *week* is satisfied is a separate question — see ``week_progress``.
        """
        if self.kind == DAILY or self.kind == WEEKLY_TARGET:
            return True
        if self.kind == WEEKDAYS:
            return bool(self.weekday_mask & (1 << day.weekday()))
        if self.kind == INTERVAL:
            if self.anchor and day < self.anchor:
                return False
            base = self.anchor or day
            return (day - base).days % max(self.interval_days, 1) == 0
        return True

    def due_on_or_before(self, day):
        """Latest due day <= ``day``, or None if the schedule has none."""
        if self.kind in (DAILY, WEEKLY_TARGET):
            return day
        if self.kind == WEEKDAYS:
            if not self.weekday_mask:
                return None
            for back in range(7):
                candidate = day - datetime.timedelta(days=back)
                if self.is_due(candidate):
                    return candidate
            return None
        if self.kind == INTERVAL:
            step = max(self.interval_days, 1)
            if self.anchor:
                if day < self.anchor:
                    return None
                return day - datetime.timedelta(days=(day - self.anchor).days % step)
            return day
        return day

    def prev_due(self, day):
        """Latest due day strictly before ``day``, or None."""
        return self.due_on_or_before(day - ONE_DAY)

    def due_days_between(self, start, end):
        """Every due day in the inclusive range, oldest first."""
        if end < start:
            return []
        days = []
        day = start
        while day <= end:
            if self.is_due(day):
                days.append(day)
            day += ONE_DAY
        return days

    # -- weekly-target helpers ------------------------------------------------

    def week_progress(self, checked, day):
        """(done, target, still_possible) for the week containing ``day``.

        ``done`` counts only days up to and including ``day``; ``still_possible``
        is the best total the week could still reach given the days left in it.
        """
        start = week_start(day)
        done = sum(1 for d in checked if start <= d <= day)
        days_left = 6 - day.weekday()
        return done, self.weekly_target, done + days_left

    # -- streaks --------------------------------------------------------------

    def current_streak(self, checked, today):
        """Length of the run of completions ending at (or just before) today.

        An unfinished *today* never breaks a streak — it is still pending. The
        same courtesy extends to a weekly target that is behind but can still
        be met before the week is out.
        """
        if self.is_weekly:
            return self._current_streak_weekly(checked, today)
        return self._current_streak_daily(checked, today)

    def _current_streak_daily(self, checked, today):
        if not checked:
            return StreakResult(0, "days", 0, False)

        budget = _FreezeBudget(self.freeze_budget)
        day = self.due_on_or_before(today)
        # Today (or the most recent due day, if today isn't one) is still open
        # if it hasn't been done yet — skip past it rather than counting a miss.
        if day is not None and day == today and day not in checked:
            day = self.prev_due(day)

        # Nothing before the first ever check-in can extend a streak, and days
        # from before the habit existed must not quietly consume freezes.
        earliest = min(checked)
        streak = 0
        walked = 0
        while day is not None and day >= earliest and walked < MAX_LOOKBACK_DAYS:
            if day in checked:
                streak += 1
            elif not budget.take(day):
                break
            walked += 1
            day = self.prev_due(day)
        return StreakResult(streak, "days", budget.used, budget.used > 0)

    def _current_streak_weekly(self, checked, today):
        if not checked:
            return StreakResult(0, "weeks", 0, False)

        budget = _FreezeBudget(self.freeze_budget)
        earliest_week = week_start(min(checked))
        start = week_start(today)
        done, target, possible = self.week_progress(checked, today)

        streak = 0
        if done >= target:
            streak += 1  # this week is already banked
        elif possible >= target:
            pass  # still achievable — pending, neither counted nor a break
        elif not budget.take(start):
            # The week can no longer be met and no freeze covers it: the streak
            # is already broken, and saying otherwise would be a lie the user
            # discovers on Monday.
            return StreakResult(0, "weeks", budget.used, False)

        start -= ONE_WEEK
        walked = 0
        # Stop at the week of the first check-in, for the same reason the daily
        # walk stops at the first check-in: there is no history before it.
        while start >= earliest_week and walked < MAX_LOOKBACK_DAYS // 7:
            count = sum(1 for d in checked if start <= d <= start + datetime.timedelta(days=6))
            if count >= target:
                streak += 1
            elif not budget.take(start):
                break
            start -= ONE_WEEK
            walked += 1
        return StreakResult(streak, "weeks", budget.used, budget.used > 0)

    def longest_streak(self, checked):
        """Best run ever recorded. Freezes never apply — this is the honest best."""
        if not checked:
            return 0
        if self.is_weekly:
            return self._longest_streak_weekly(checked)

        first, last = min(checked), max(checked)
        # Only due days matter, so a Mon/Wed/Fri habit's run isn't broken by a
        # Tuesday nobody expected it to cover.
        longest = run = 0
        for day in self.due_days_between(first, last):
            run = run + 1 if day in checked else 0
            longest = max(longest, run)
        return longest

    def _longest_streak_weekly(self, checked):
        start = week_start(min(checked))
        end = week_start(max(checked))
        longest = run = 0
        while start <= end:
            count = sum(
                1 for d in checked if start <= d <= start + datetime.timedelta(days=6)
            )
            run = run + 1 if count >= self.weekly_target else 0
            longest = max(longest, run)
            start += ONE_WEEK
        return longest

    # -- completion -----------------------------------------------------------

    def completion_rate(self, checked, today, days=30):
        """Share of the last ``days`` days' expectations that were met, 0..1.

        The denominator is the number of days the habit was actually *due*, not
        the calendar length, so a three-days-a-week habit isn't scored as if it
        had failed the other four. Weekly targets are scored per week, with
        edge weeks scaled down to the part that falls inside the window.
        """
        if days <= 0:
            return 0.0
        start = today - datetime.timedelta(days=days - 1)
        if self.is_weekly:
            return self._completion_rate_weekly(checked, start, today)

        due = self.due_days_between(start, today)
        if not due:
            return 0.0
        met = sum(1 for day in due if day in checked)
        return round(met / len(due), 3)

    def _completion_rate_weekly(self, checked, start, end):
        achieved = expected = 0.0
        cursor = week_start(start)
        while cursor <= end:
            week_end = cursor + datetime.timedelta(days=6)
            # Scale the target to however much of this week the window covers,
            # so a window that clips a week in half doesn't score it as a miss.
            covered = (min(week_end, end) - max(cursor, start)).days + 1
            target = max(1.0, self.weekly_target * covered / 7)
            count = sum(1 for d in checked if max(cursor, start) <= d <= min(week_end, end))
            achieved += min(count, target)
            expected += target
            cursor += ONE_WEEK
        if not expected:
            return 0.0
        return round(achieved / expected, 3)


class _FreezeBudget:
    """Tracks freeze consumption per calendar month during a streak walk."""

    def __init__(self, per_month):
        self.per_month = max(per_month, 0)
        self.used = 0
        self._by_month = {}

    def take(self, day):
        """Spend a freeze for ``day``'s month; False if that month is exhausted."""
        if self.per_month <= 0:
            return False
        key = (day.year, day.month)
        spent = self._by_month.get(key, 0)
        if spent >= self.per_month:
            return False
        self._by_month[key] = spent + 1
        self.used += 1
        return True
