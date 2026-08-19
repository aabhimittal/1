"""Reading a habit's history back to the person living it.

A heatmap shows what happened; these functions try to say something useful
about it — which day of the week keeps failing, whether the last fortnight is
better or worse than the one before it, and what is about to break today.
"""
import datetime

from . import schedule

WEEKDAY_LABELS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Below this, a change in completion rate is noise from a short window rather
# than a trend worth telling someone about.
MOMENTUM_THRESHOLD = 0.05


def weekday_breakdown(sched, checked, today, window_days):
    """Completion rate per weekday, counting only days the habit was due."""
    start = today - datetime.timedelta(days=window_days - 1)
    due = [0] * 7
    done = [0] * 7
    for day in sched.due_days_between(start, today):
        due[day.weekday()] += 1
        if day in checked:
            done[day.weekday()] += 1
    return [
        {
            "weekday": i,
            "label": WEEKDAY_LABELS[i],
            "due": due[i],
            "completed": done[i],
            "rate": round(done[i] / due[i], 3) if due[i] else 0.0,
        }
        for i in range(7)
    ]


def _extreme(breakdown, best):
    """Pick the strongest or weakest weekday, ignoring days with no history.

    Ties break toward the earlier weekday so repeated calls agree with
    each other — an unstable "your worst day is…" is worse than no answer.
    """
    scored = [row for row in breakdown if row["due"] > 0]
    if not scored:
        return None
    key = (lambda r: (-r["rate"], r["weekday"])) if best else (lambda r: (r["rate"], r["weekday"]))
    return min(scored, key=key)


def assess_risk(habit, sched, checked, today, streak):
    """Whether today is a day this habit is about to lose ground, and why."""
    if sched.is_weekly:
        done, target, possible = sched.week_progress(checked, today)
        if done >= target:
            return False, ""
        if possible < target:
            return True, (
                f"This week's target of {target} can no longer be met "
                f"({done} done, {6 - today.weekday()} days left)."
            )
        if possible == target:
            return True, (
                f"{target - done} left to hit this week's target, with exactly "
                f"{6 - today.weekday() + 1} days to do it."
            )
        return False, ""

    if not sched.is_due(today):
        return False, ""
    if today in checked:
        return False, ""
    if streak.length == 0:
        return False, ""
    if habit.freeze_budget > 0:
        return True, (
            f"Due today. A {streak.length}-day streak rides on it, though a "
            f"freeze can absorb one miss."
        )
    return True, f"Due today, and a {streak.length}-day streak ends if it is missed."


def for_habit(habit, today=None, window_days=30, checked=None):
    """Full insight payload for one habit."""
    today = today or habit.local_today()
    checked = habit.checked_dates() if checked is None else checked
    sched = habit.schedule

    rate = sched.completion_rate(checked, today, window_days)
    # The window immediately before this one, for a like-for-like comparison.
    previous_end = today - datetime.timedelta(days=window_days)
    previous = sched.completion_rate(checked, previous_end, window_days)
    momentum = round(rate - previous, 3)

    if momentum > MOMENTUM_THRESHOLD:
        trend = "rising"
    elif momentum < -MOMENTUM_THRESHOLD:
        trend = "falling"
    else:
        trend = "steady"

    breakdown = weekday_breakdown(sched, checked, today, window_days)
    streak = sched.current_streak(checked, today)
    at_risk, reason = assess_risk(habit, sched, checked, today, streak)

    return {
        "habit_id": habit.id,
        "name": habit.name,
        "schedule_label": sched.describe(),
        "window_days": window_days,
        "completion_rate": rate,
        "previous_rate": previous,
        "momentum": momentum,
        "trend": trend,
        "best_weekday": _extreme(breakdown, best=True),
        "worst_weekday": _extreme(breakdown, best=False),
        "weekday_breakdown": breakdown,
        "at_risk": at_risk,
        "risk_reason": reason,
    }
