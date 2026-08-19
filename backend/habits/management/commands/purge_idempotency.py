"""Expire stored idempotency records.

The table is append-only by design, so without this it grows for the life of
the deployment. Records only need to outlive a client's retry window; a day is
generous for that, and keeping them longer means an unrelated key collision
years later replays an answer nobody remembers asking for.
"""
import datetime

from django.core.management.base import BaseCommand

from habits import clock
from habits.models import IdempotencyRecord


class Command(BaseCommand):
    help = "Delete idempotency records older than the retention window."

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours", type=int, default=24, help="Retention window in hours."
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be deleted without deleting it.",
        )

    def handle(self, *args, **options):
        cutoff = clock.now() - datetime.timedelta(hours=options["hours"])
        stale = IdempotencyRecord.objects.filter(created_at__lt=cutoff)
        count = stale.count()
        if options["dry_run"]:
            self.stdout.write(f"Would delete {count} record(s) older than {cutoff}.")
            return
        stale.delete()
        self.stdout.write(
            self.style.SUCCESS(f"Deleted {count} record(s) older than {cutoff}.")
        )
