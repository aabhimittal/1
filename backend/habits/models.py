import datetime

from django.db import models


class Habit(models.Model):
    """A recurring habit the user wants to build, checked off day by day."""

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    emoji = models.CharField(max_length=8, blank=True, default="")
    color = models.CharField(max_length=7, default="#6366f1")
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["archived", "-created_at"]

    def __str__(self):
        return self.name

    def checked_dates(self):
        return set(self.checkins.values_list("date", flat=True))

    def current_streak(self, today=None):
        """Consecutive checked days ending today, or yesterday if today is
        still pending (an unfinished today shouldn't break the streak)."""
        today = today or datetime.date.today()
        dates = self.checked_dates()
        if not dates:
            return 0
        day = today if today in dates else today - datetime.timedelta(days=1)
        streak = 0
        while day in dates:
            streak += 1
            day -= datetime.timedelta(days=1)
        return streak

    def longest_streak(self):
        dates = sorted(self.checked_dates())
        if not dates:
            return 0
        longest = run = 1
        for prev, cur in zip(dates, dates[1:]):
            run = run + 1 if (cur - prev).days == 1 else 1
            longest = max(longest, run)
        return longest

    def completion_rate(self, days=30, today=None):
        """Fraction of the last `days` days (ending today) that were checked."""
        today = today or datetime.date.today()
        window_start = today - datetime.timedelta(days=days - 1)
        checked = sum(1 for d in self.checked_dates() if window_start <= d <= today)
        return round(checked / days, 3)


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

    def __str__(self):
        return f"{self.habit.name} @ {self.date}"
