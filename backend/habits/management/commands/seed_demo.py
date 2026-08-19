"""Seed the database with demo habits and realistic check-in history."""
import datetime
import random

from django.core.management.base import BaseCommand

from habits import schedule
from habits.models import CheckIn, Habit

DEMO_HABITS = [
    {
        "name": "Read 20 minutes",
        "emoji": "📚",
        "color": "#22c55e",
        "rate": 0.8,
        "schedule_type": schedule.DAILY,
        "freeze_budget": 2,
    },
    {
        "name": "Morning run",
        "emoji": "🏃",
        "color": "#f59e0b",
        "rate": 0.75,
        "schedule_type": schedule.WEEKDAYS,
        "weekdays": [0, 2, 4],  # Mon / Wed / Fri
    },
    {
        "name": "Meditate",
        "emoji": "🧘",
        "color": "#6366f1",
        "rate": 0.7,
        "schedule_type": schedule.DAILY,
    },
    {
        "name": "Deep clean",
        "emoji": "🧽",
        "color": "#0ea5e9",
        "rate": 0.9,
        "schedule_type": schedule.INTERVAL,
        "interval_days": 7,
    },
    {
        "name": "Strength training",
        "emoji": "🏋️",
        "color": "#a855f7",
        "rate": 0.45,
        "schedule_type": schedule.WEEKLY_TARGET,
        "weekly_target": 3,
    },
    {
        "name": "No sugar",
        "emoji": "🍬",
        "color": "#ef4444",
        "rate": 0.4,
        "schedule_type": schedule.DAILY,
    },
]


class Command(BaseCommand):
    help = "Create demo habits with ~90 days of check-in history."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=90)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument(
            "--timezone",
            default="UTC",
            help="IANA zone the demo habits live in, e.g. America/Los_Angeles.",
        )

    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        for spec in DEMO_HABITS:
            spec = dict(spec)
            rate = spec.pop("rate")
            weekdays = spec.pop("weekdays", None)
            habit, created = Habit.objects.get_or_create(
                name=spec["name"],
                defaults={
                    **spec,
                    "timezone": options["timezone"],
                    "weekday_mask": (
                        schedule.weekdays_to_mask(weekdays)
                        if weekdays
                        else schedule.ALL_WEEKDAYS
                    ),
                    "start_date": None,
                },
            )
            if not created:
                self.stdout.write(f"Skipping existing habit: {habit.name}")
                continue

            # Backdate the anchor so interval habits have history to show.
            today = habit.local_today()
            habit.start_date = today - datetime.timedelta(days=options["days"])
            habit.save(update_fields=["start_date"])

            sched = habit.schedule
            made = []
            for offset in range(options["days"]):
                day = today - datetime.timedelta(days=offset)
                if sched.is_due(day) and rng.random() < rate:
                    made.append(CheckIn(habit=habit, date=day))
            CheckIn.objects.bulk_create(made)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Created {habit.name} ({sched.describe()}) with {len(made)} check-ins"
                )
            )
