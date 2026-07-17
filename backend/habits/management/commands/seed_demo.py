"""Seed the database with demo habits and realistic check-in history."""
import datetime
import random

from django.core.management.base import BaseCommand

from habits.models import CheckIn, Habit

DEMO_HABITS = [
    {"name": "Read 20 minutes", "emoji": "📚", "color": "#22c55e", "rate": 0.8},
    {"name": "Morning run", "emoji": "🏃", "color": "#f59e0b", "rate": 0.55},
    {"name": "Meditate", "emoji": "🧘", "color": "#6366f1", "rate": 0.7},
    {"name": "No sugar", "emoji": "🍬", "color": "#ef4444", "rate": 0.4},
]


class Command(BaseCommand):
    help = "Create demo habits with ~90 days of check-in history."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=90)
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        today = datetime.date.today()
        for spec in DEMO_HABITS:
            habit, created = Habit.objects.get_or_create(
                name=spec["name"],
                defaults={"emoji": spec["emoji"], "color": spec["color"]},
            )
            if not created:
                self.stdout.write(f"Skipping existing habit: {habit.name}")
                continue
            made = 0
            for offset in range(options["days"]):
                if rng.random() < spec["rate"]:
                    CheckIn.objects.create(
                        habit=habit, date=today - datetime.timedelta(days=offset)
                    )
                    made += 1
            self.stdout.write(
                self.style.SUCCESS(f"Created {habit.name} with {made} check-ins")
            )
